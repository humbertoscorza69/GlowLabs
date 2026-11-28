/**
 * Same-origin proxy to the GlowLabs API. The browser only ever talks to this
 * web origin, so the session cookie stays first-party and the API can remain
 * bound to loopback. No business logic or authorization lives here: the API
 * authenticates and authorizes every request.
 *
 * JSON requests are small and are forwarded whole. Anything else is a file
 * upload and is piped through without buffering, so its size never has to fit
 * in this process's memory. Responses are always streamed.
 */
import http from "node:http";
import { Readable } from "node:stream";
import type { ReadableStream as NodeWebStream } from "node:stream/web";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const API_ORIGIN = `http://${process.env.GLOWLABS_API_HOST ?? "127.0.0.1"}:${
  process.env.GLOWLABS_API_PORT ?? "8100"
}`;
const UPLOAD_MAX_BYTES = Number(process.env.GLOWLABS_UPLOAD_MAX_BYTES ?? 200 * 1024 * 1024);

const FORWARDED = [
  "cookie", "content-type", "accept", "origin", "x-csrf-token", "idempotency-key", "x-filename",
];
const RETURNED = [
  "content-type", "content-length", "content-disposition", "content-security-policy",
  "x-content-type-options",
];

type Context = { params: Promise<{ path: string[] }> };
interface Upstream {
  status: number;
  header(name: string): string | null;
  cookies: string[];
  body: BodyInit | null;
}

function failure(status: number, code: string, message: string, retryable: boolean): NextResponse {
  return NextResponse.json(
    { error: { code, message, retryable, correlation_id: null, details: [] } },
    { status },
  );
}

async function forwardBuffered(target: string, request: NextRequest, headers: Headers): Promise<Upstream> {
  const hasBody = !["GET", "HEAD"].includes(request.method);
  const response = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    redirect: "manual",
    cache: "no-store",
  });
  return {
    status: response.status,
    header: (name) => response.headers.get(name),
    cookies: response.headers.getSetCookie(),
    body: response.body,
  };
}

/** Pipe the request body to the API as it arrives. Uses the Node HTTP client
 * rather than fetch: fetch cannot report a 401 answer to a streamed body. */
function forwardStreamed(target: string, request: NextRequest, headers: Headers): Promise<Upstream> {
  return new Promise((resolve, reject) => {
    const outgoing: Record<string, string> = Object.fromEntries(headers);
    const length = request.headers.get("content-length");
    if (length) outgoing["content-length"] = length;
    const upstream = http.request(target, { method: request.method, headers: outgoing }, (response) => {
      const single = (name: string) => {
        const value = response.headers[name];
        return Array.isArray(value) ? value.join(", ") : (value ?? null);
      };
      resolve({
        status: response.statusCode ?? 502,
        header: single,
        cookies: response.headers["set-cookie"] ?? [],
        body: Readable.toWeb(response) as unknown as BodyInit,
      });
    });
    upstream.on("error", reject);
    const source = Readable.fromWeb(request.body as unknown as NodeWebStream<Uint8Array>);
    source.on("error", (error) => upstream.destroy(error));
    source.pipe(upstream);
  });
}

async function proxy(request: NextRequest, context: Context): Promise<NextResponse> {
  const { path } = await context.params;
  const target = `${API_ORIGIN}/api/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARDED) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const isJson = (request.headers.get("content-type") ?? "application/json").startsWith("application/json");
  const streamed = !["GET", "HEAD"].includes(request.method) && request.body !== null && !isJson;
  // Refuse an oversized upload before reading it. The API enforces the same
  // limit again while it receives the stream.
  if (streamed && Number(request.headers.get("content-length") ?? 0) > UPLOAD_MAX_BYTES) {
    return failure(413, "upload_too_large", "The file exceeds the upload limit.", false);
  }

  let upstream: Upstream;
  try {
    upstream = await (streamed ? forwardStreamed : forwardBuffered)(target, request, headers);
  } catch {
    return failure(502, "api_unavailable", "The API is not reachable.", true);
  }

  const responseHeaders = new Headers({ "cache-control": "no-store" });
  for (const name of RETURNED) {
    const value = upstream.header(name);
    if (value) responseHeaders.set(name, value);
  }
  for (const cookie of upstream.cookies) {
    responseHeaders.append("set-cookie", cookie);
  }
  return new NextResponse(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as PUT, proxy as DELETE };
