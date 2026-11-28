/**
 * Same-origin proxy to the GlowLabs API. The browser only ever talks to this
 * web origin, so the session cookie stays first-party and the API can remain
 * bound to loopback. No business logic or authorization lives here: the API
 * authenticates and authorizes every request.
 */
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const API_ORIGIN = `http://${process.env.GLOWLABS_API_HOST ?? "127.0.0.1"}:${
  process.env.GLOWLABS_API_PORT ?? "8100"
}`;

const FORWARDED = ["cookie", "content-type", "accept", "origin", "x-csrf-token", "idempotency-key"];

type Context = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: Context): Promise<NextResponse> {
  const { path } = await context.params;
  const target = `${API_ORIGIN}/api/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARDED) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const hasBody = !["GET", "HEAD"].includes(request.method);

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "api_unavailable",
          message: "The API is not reachable.",
          retryable: true,
          correlation_id: null,
          details: [],
        },
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers({ "cache-control": "no-store" });
  const contentType = upstream.headers.get("content-type");
  if (contentType) responseHeaders.set("content-type", contentType);
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("set-cookie", cookie);
  }
  return new NextResponse(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as PUT, proxy as DELETE };
