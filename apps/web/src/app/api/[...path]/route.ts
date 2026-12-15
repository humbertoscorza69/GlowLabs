/**
 * Same-origin proxy to the GlowLabs API. The browser only ever talks to this
 * web origin, so the session cookie stays first-party and the API can remain
 * bound to loopback. No business logic or authorization lives here: the API
 * authenticates and authorizes every request.
 *
 * Every request body is bounded, whatever the client declares:
 *
 * - An asset upload (POST to a path ending in `/assets`) is piped through
 *   without buffering and may carry up to GLOWLABS_UPLOAD_MAX_BYTES.
 * - Every other body is read into memory and may carry up to
 *   GLOWLABS_PROXY_JSON_MAX_BYTES (default 1 MiB).
 *
 * Which limit applies is decided by the endpoint, never by Content-Type. A
 * declared Content-Length over the limit is refused before reading; the bytes
 * actually received are counted as well, so a missing or false Content-Length
 * and chunked bodies are held to the same limit. The API enforces its own
 * upload limit again. Responses are always streamed.
 *
 * Redirects are never followed here: the Node HTTP client does not follow
 * them, and `location` is returned so the browser follows (the Instagram
 * authorization callback answers 303 to this same web origin).
 */
import http from "node:http";
import { Readable, Transform, pipeline } from "node:stream";
import type { ReadableStream as NodeWebStream } from "node:stream/web";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

function positiveInt(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : fallback;
}

const API_ORIGIN = `http://${process.env.GLOWLABS_API_HOST ?? "127.0.0.1"}:${
  process.env.GLOWLABS_API_PORT ?? "8100"
}`;
const UPLOAD_MAX_BYTES = positiveInt(process.env.GLOWLABS_UPLOAD_MAX_BYTES, 200 * 1024 * 1024);
const JSON_MAX_BYTES = positiveInt(process.env.GLOWLABS_PROXY_JSON_MAX_BYTES, 1024 * 1024);
/** The API must start answering, and an upload must keep moving, within this time. */
const UPSTREAM_TIMEOUT_MS = positiveInt(process.env.GLOWLABS_PROXY_TIMEOUT_MS, 120_000);

/**
 * `x-forwarded-for` is passed on as this server received it, so the API can
 * rate-limit by client address. Next.js fills it with the socket peer only
 * when the request has none, and keeps whatever a client sends: the API
 * trusts it only as far as GLOWLABS_TRUSTED_PROXY_HOPS says (0 by default:
 * not at all; 1 behind one reverse proxy that appends the address).
 */
const FORWARDED = [
  "cookie", "content-type", "accept", "origin", "x-csrf-token", "idempotency-key", "x-filename",
  "x-forwarded-for",
];
const RETURNED = [
  "content-type", "content-length", "content-disposition", "content-security-policy",
  "x-content-type-options", "location", "retry-after",
];

type Context = { params: Promise<{ path: string[] }> };
interface Upstream {
  status: number;
  header(name: string): string | null;
  cookies: string[];
  body: BodyInit | null;
}

class BodyTooLarge extends Error {}
class BodyLengthMismatch extends Error {}
class UpstreamTimeout extends Error {}

function failure(status: number, code: string, message: string, retryable: boolean): NextResponse {
  return NextResponse.json(
    { error: { code, message, retryable, correlation_id: null, details: [] } },
    { status, headers: { "cache-control": "no-store" } },
  );
}

function tooLarge(upload: boolean): NextResponse {
  return upload
    ? failure(413, "upload_too_large", "The file exceeds the upload limit.", false)
    : failure(413, "request_too_large", "The request body exceeds the limit.", false);
}

/** Asset uploads are the only endpoint whose body is a file. */
function isAssetUpload(method: string, path: string[]): boolean {
  return method === "POST" && path.length > 1 && path[path.length - 1] === "assets";
}

/** Read a small body into memory, stopping as soon as it passes `limit`. */
async function readBounded(body: ReadableStream<Uint8Array>, limit: number): Promise<Buffer> {
  const reader = body.getReader();
  const chunks: Uint8Array[] = [];
  let received = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      received += value.byteLength;
      if (received > limit) throw new BodyTooLarge();
      chunks.push(value);
    }
  } catch (error) {
    await reader.cancel().catch(() => undefined);
    throw error;
  }
  return Buffer.concat(chunks, received);
}

/**
 * Send one request to the API with the Node HTTP client (fetch cannot report
 * an early 401 answer to a streamed body). `body` is a buffer, or a stream
 * that is counted while it is piped. Settles exactly once; on any failure the
 * upstream request and the incoming body are both destroyed.
 */
function forward(
  target: string,
  method: string,
  headers: Headers,
  body: Buffer | ReadableStream<Uint8Array> | null,
  limit: number,
  declaredLength: number | null,
  signal: AbortSignal,
): Promise<Upstream> {
  return new Promise((resolve, reject) => {
    const outgoing: Record<string, string> = Object.fromEntries(headers);
    if (Buffer.isBuffer(body)) outgoing["content-length"] = String(body.length);
    else if (body && declaredLength !== null) outgoing["content-length"] = String(declaredLength);

    let settled = false;
    let incoming: http.IncomingMessage | null = null;
    const upstream = http.request(target, { method, headers: outgoing });
    const source = body && !Buffer.isBuffer(body)
      ? Readable.fromWeb(body as unknown as NodeWebStream<Uint8Array>)
      : null;

    let meter: Transform | null = null;
    const release = (error: Error) => {
      source?.destroy();
      meter?.destroy();
      upstream.destroy(error);
      incoming?.destroy();
      if (!settled) {
        settled = true;
        reject(error);
      }
    };
    const fail = (error: Error) => {
      if (incoming) {
        // The API has already answered (for example 401 before the upload
        // finished). Stop reading the body; the answer still goes back.
        source?.destroy();
        meter?.destroy();
      } else {
        release(error);
      }
    };
    const onAbort = () => release(new Error("client disconnected"));
    signal.addEventListener("abort", onAbort, { once: true });
    upstream.on("close", () => {
      if (!incoming) signal.removeEventListener("abort", onAbort);
    });

    upstream.setTimeout(UPSTREAM_TIMEOUT_MS, () => fail(new UpstreamTimeout()));
    upstream.on("error", fail);
    upstream.on("response", (response) => {
      incoming = response;
      upstream.setTimeout(0);
      response.on("close", () => signal.removeEventListener("abort", onAbort));
      if (settled) {
        response.destroy();
        return;
      }
      settled = true;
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

    if (signal.aborted) {
      onAbort();
    } else if (source) {
      let received = 0;
      meter = new Transform({
        transform(chunk: Buffer, _encoding, done) {
          received += chunk.length;
          if (received > limit) done(new BodyTooLarge());
          else if (declaredLength !== null && received > declaredLength) done(new BodyLengthMismatch());
          else done(null, chunk);
        },
        flush(done) {
          done(declaredLength !== null && received !== declaredLength ? new BodyLengthMismatch() : null);
        },
      });
      // The last hop is a plain pipe: a failing body must not tear down an
      // answer the API has already started.
      pipeline(source, meter, (error) => {
        if (error) fail(error);
      });
      meter.pipe(upstream);
    } else {
      upstream.end(body ?? undefined);
    }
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

  const mayHaveBody = !["GET", "HEAD"].includes(request.method);
  const upload = isAssetUpload(request.method, path);
  const limit = upload ? UPLOAD_MAX_BYTES : JSON_MAX_BYTES;
  let declaredLength: number | null = null;
  if (mayHaveBody) {
    // Refuse a declared oversize before reading anything. What is actually
    // received is counted below as well: this header is not trusted.
    const declared = request.headers.get("content-length");
    if (declared !== null) {
      if (!/^\d{1,15}$/.test(declared)) {
        return failure(400, "invalid_content_length", "The Content-Length header is not valid.", false);
      }
      declaredLength = Number(declared);
      if (declaredLength > limit) return tooLarge(upload);
    }
  }

  let upstream: Upstream;
  try {
    let body: Buffer | ReadableStream<Uint8Array> | null = null;
    if (mayHaveBody && request.body !== null) {
      body = upload ? request.body : await readBounded(request.body, limit);
    }
    upstream = await forward(target, request.method, headers, body, limit, declaredLength, request.signal);
  } catch (error) {
    if (error instanceof BodyTooLarge) return tooLarge(upload);
    if (error instanceof BodyLengthMismatch) {
      return failure(400, "invalid_content_length", "The body does not match its Content-Length.", false);
    }
    if (error instanceof UpstreamTimeout) {
      return failure(504, "api_timeout", "The API did not answer in time.", true);
    }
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
