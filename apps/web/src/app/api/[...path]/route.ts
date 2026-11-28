/**
 * Same-origin proxy to the GlowLabs API. The browser only ever talks to this
 * web origin, so the session cookie stays first-party and the API can remain
 * bound to loopback. No business logic or authorization lives here: the API
 * authenticates and authorizes every request.
 *
 * Bodies are streamed in both directions, so an upload or download never has
 * to fit in this process's memory.
 */
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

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

function failure(status: number, code: string, message: string, retryable: boolean): NextResponse {
  return NextResponse.json(
    { error: { code, message, retryable, correlation_id: null, details: [] } },
    { status },
  );
}

async function proxy(request: NextRequest, context: Context): Promise<NextResponse> {
  const { path } = await context.params;
  const target = `${API_ORIGIN}/api/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARDED) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const hasBody = !["GET", "HEAD"].includes(request.method) && request.body !== null;
  // Refuse an oversized upload before reading it. The API enforces the same
  // limit again while it receives the stream.
  if (hasBody && Number(request.headers.get("content-length") ?? 0) > UPLOAD_MAX_BYTES) {
    return failure(413, "upload_too_large", "The file exceeds the upload limit.", false);
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      // Required by fetch to send a streamed request body.
      ...(hasBody ? { duplex: "half" } : {}),
      redirect: "manual",
      cache: "no-store",
    } as RequestInit);
  } catch {
    return failure(502, "api_unavailable", "The API is not reachable.", true);
  }

  const responseHeaders = new Headers({ "cache-control": "no-store" });
  for (const name of RETURNED) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("set-cookie", cookie);
  }
  return new NextResponse(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as PUT, proxy as DELETE };
