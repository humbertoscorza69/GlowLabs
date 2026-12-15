// The real proxy route against a local fake API on 127.0.0.1 (FND-R3).
// Limits are tiny on purpose: nothing here allocates more than a few KiB.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import Module, { createRequire } from "node:module";
import path from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(web, "package.json"));
const ts = require("typescript");
const { NextRequest } = require("next/server");

const UPLOAD_LIMIT = 64;
const JSON_LIMIT = 32;
const ASSETS = ["v1", "orgs", "o1", "brands", "b1", "assets"];

/** Compile route.ts as it is and load it with the given settings. */
function loadRoute(env) {
  Object.assign(process.env, env);
  const source = fs.readFileSync(path.join(web, "src/app/api/[...path]/route.ts"), "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;
  const route = new Module(path.join(web, "proxy-under-test.cjs"));
  route.filename = path.join(web, "proxy-under-test.cjs");
  route.paths = Module._nodeModulePaths(web);
  route._compile(compiled, route.filename);
  return route.exports;
}

/** Fake API. Records what reached it. */
const seen = [];
const api = http.createServer((req, res) => {
  const record = { method: req.method, url: req.url, headers: req.headers, bytes: 0, complete: false, closed: false };
  seen.push(record);
  req.on("close", () => { record.closed = true; });
  if (req.url.startsWith("/api/v1/hang")) return;
  if (req.url.startsWith("/api/v1/deny")) {
    // Answer before reading the body, like an expired session on upload.
    res.writeHead(401, { "content-type": "application/json", "set-cookie": ["glowlabs_session=; Max-Age=0"] });
    res.end(JSON.stringify({ error: { code: "not_authenticated" } }));
    req.resume();
    return;
  }
  const chunks = [];
  req.on("data", (chunk) => { record.bytes += chunk.length; chunks.push(chunk); });
  req.on("end", () => {
    record.complete = true;
    record.body = Buffer.concat(chunks).toString("utf8");
    if (req.url.startsWith("/api/v1/meta/oauth/callback")) {
      res.writeHead(303, { location: "http://127.0.0.1:3100/brands/b1?instagram=connected", "set-cookie": ["c=3; Path=/"] });
      res.end();
      return;
    }
    if (req.url.startsWith("/api/v1/meta/client-link/start")) {
      res.writeHead(200, {
        "content-type": "application/json",
        "set-cookie": ["glowlabs_connect=tok123; Max-Age=3600; Path=/api/v1/meta; HttpOnly; SameSite=lax"],
      });
      res.end(JSON.stringify({ authorization_url: "/api/v1/meta/mock/dialog?state=s" }));
      return;
    }
    if (req.url.startsWith("/api/v1/meta/client-link/result")) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ cookie: req.headers.cookie ?? null }));
      return;
    }
    if (req.url.startsWith("/api/v1/meta/client-link/inspect")) {
      res.writeHead(429, { "content-type": "application/json", "retry-after": "37" });
      res.end(JSON.stringify({ error: { code: "rate_limited", message: "slow down", retryable: true, details: [] } }));
      return;
    }
    if (req.url.startsWith("/api/v1/meta/mock/dialog")) {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8", "content-security-policy": "default-src 'none'" });
      res.end('<p id="mock-notice">This is not Meta</p>');
      return;
    }
    if (req.url.startsWith("/api/v1/download")) {
      res.writeHead(200, {
        "content-type": "application/octet-stream", "content-disposition": 'attachment; filename="a.bin"',
        "x-content-type-options": "nosniff", "x-internal": "must-not-leak",
      });
      res.write("first-");
      setTimeout(() => res.end("second"), 20);
      return;
    }
    res.writeHead(200, { "content-type": "application/json", "set-cookie": ["a=1; Path=/", "b=2; Path=/"] });
    res.end(JSON.stringify({ received: record.bytes }));
  });
});

let route;
before(async () => {
  await new Promise((resolve) => api.listen(0, "127.0.0.1", resolve));
  route = loadRoute({
    GLOWLABS_API_HOST: "127.0.0.1", GLOWLABS_API_PORT: String(api.address().port),
    GLOWLABS_UPLOAD_MAX_BYTES: String(UPLOAD_LIMIT), GLOWLABS_PROXY_JSON_MAX_BYTES: String(JSON_LIMIT),
    GLOWLABS_PROXY_TIMEOUT_MS: "400",
  });
});
after(() => { api.closeAllConnections(); api.close(); });

function call(method, segments, { headers = {}, body, signal, search = "", using = route } = {}) {
  const init = { method, headers, signal };
  if (body !== undefined) Object.assign(init, { body, duplex: "half" });
  const request = new NextRequest(`http://127.0.0.1:3100/api/${segments.join("/")}${search}`, init);
  return using[method](request, { params: Promise.resolve({ path: segments }) });
}

/** A body sent in pieces with no Content-Length. Records whether it was cancelled. */
function chunked(pieces, size, state = {}) {
  let sent = 0;
  return new ReadableStream({
    pull(controller) {
      if (sent === pieces) return controller.close();
      sent += 1;
      state.sent = sent;
      controller.enqueue(new Uint8Array(size).fill(97));
    },
    cancel() { state.cancelled = true; },
  });
}

async function errorCode(response) {
  return (await response.json()).error.code;
}
const reached = (prefix) => seen.filter((r) => r.url.startsWith(prefix));
const settle = () => new Promise((resolve) => setTimeout(resolve, 60));

test("declared oversize is refused before reading, whatever the content type", async () => {
  for (const [segments, headers, code] of [
    [["v1", "orgs", "early-json"], { "content-type": "application/json", "content-length": "33" }, "request_too_large"],
    [["v1", "orgs", "early-none"], { "content-length": "33" }, "request_too_large"],
    // The reviewed bypass: a file sent to the upload endpoint as "JSON".
    [["v1", "early", "assets"], { "content-type": "application/json", "content-length": "65" }, "upload_too_large"],
    [["v1", "early2", "assets"], { "content-length": "65" }, "upload_too_large"],
  ]) {
    const state = {};
    const response = await call("POST", segments, { headers, body: chunked(100, 16, state) });
    assert.equal(response.status, 413);
    assert.equal(await errorCode(response), code);
    assert.ok((state.sent ?? 0) <= 1, "the body must not be consumed"); // a stream prefetches one chunk
    assert.equal(reached(`/api/${segments.join("/")}`).length, 0, "the API must not be contacted");
  }
});

test("a chunked body without Content-Length is counted and cut off", async () => {
  const state = {};
  const response = await call("POST", ["v1", "orgs", "chunked-json"], {
    headers: { "content-type": "application/json" }, body: chunked(1000, 16, state),
  });
  assert.equal(response.status, 413);
  assert.equal(await errorCode(response), "request_too_large");
  assert.ok(state.sent <= 4 && state.cancelled, `read ${state.sent} chunks, cancelled=${state.cancelled}`);
  assert.equal(reached("/api/v1/orgs/chunked-json").length, 0);
});

test("a false Content-Length does not raise the limit", async () => {
  const understated = await call("POST", ["v1", "orgs", "lie-json"], {
    headers: { "content-type": "application/json", "content-length": "4" }, body: "x".repeat(JSON_LIMIT + 1),
  });
  assert.equal(understated.status, 413);
  const upload = await call("POST", ["v1", "lie", "assets"], {
    headers: { "content-type": "image/png", "content-length": "8" }, body: chunked(3, 16),
  });
  assert.equal(upload.status, 400);
  assert.equal(await errorCode(upload), "invalid_content_length");
  const garbage = await call("POST", ["v1", "orgs", "lie-garbage"], {
    headers: { "content-length": "12abc" }, body: "{}",
  });
  assert.equal(garbage.status, 400);
  await settle();
  assert.equal(reached("/api/v1/orgs/lie-").length, 0);
  assert.ok(reached("/api/v1/lie/assets").every((r) => !r.complete), "a mismatched upload must not complete");
});

test("an oversized chunked upload is stopped mid-stream", async () => {
  const state = {};
  const response = await call("POST", ["v1", "big", "assets"], {
    headers: { "content-type": "video/mp4", "x-filename": "big.mp4" }, body: chunked(1000, 16, state),
  });
  assert.equal(response.status, 413);
  assert.equal(await errorCode(response), "upload_too_large");
  assert.ok(state.sent <= 8, `read ${state.sent} chunks`);
  await settle();
  const [record] = reached("/api/v1/big/assets");
  assert.ok(record === undefined || (!record.complete && record.closed), "the API request must be aborted");
});

test("uploads within the limit arrive intact, chunked or with a length", async () => {
  const streamed = await call("POST", [...ASSETS], {
    headers: { "content-type": "image/png", "x-filename": "a.png", cookie: "glowlabs_session=s", "x-csrf-token": "t" },
    body: chunked(4, 16), search: "?kind=one",
  });
  assert.equal(streamed.status, 200);
  assert.deepEqual(await streamed.json(), { received: UPLOAD_LIMIT });
  const sized = await call("POST", [...ASSETS], {
    headers: { "content-type": "application/json", "content-length": "20" }, body: "b".repeat(20), search: "?kind=two",
  });
  assert.deepEqual(await sized.json(), { received: 20 });
  const [one] = reached("/api/v1/orgs/o1/brands/b1/assets?kind=one");
  const [two] = reached("/api/v1/orgs/o1/brands/b1/assets?kind=two");
  assert.equal(one.body, "a".repeat(64));
  assert.equal(one.headers["transfer-encoding"], "chunked");
  assert.equal(one.headers["x-filename"], "a.png");
  assert.equal(one.headers.cookie, "glowlabs_session=s");
  assert.equal(one.headers["x-csrf-token"], "t");
  assert.equal(two.headers["content-length"], "20");
  assert.equal(two.body, "b".repeat(20));
});

test("an early 401 to an upload comes back whole, with its cookie", async () => {
  const response = await call("POST", ["v1", "deny", "assets"], {
    headers: { "content-type": "image/png" }, body: chunked(4, 16),
  });
  assert.equal(response.status, 401);
  assert.equal(await errorCode(response), "not_authenticated");
  assert.deepEqual(response.headers.getSetCookie(), ["glowlabs_session=; Max-Age=0"]);
});

test("ordinary JSON requests pass through with cookies, CSRF and both Set-Cookie headers", async () => {
  const body = JSON.stringify({ name: "Lumen" });
  const response = await call("PATCH", ["v1", "orgs", "plain"], {
    headers: {
      "content-type": "application/json", cookie: "glowlabs_session=s", "x-csrf-token": "t",
      origin: "http://127.0.0.1:3100", "idempotency-key": "k-1", "x-forwarded-for": "10.0.0.1",
    },
    body,
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { received: body.length });
  assert.deepEqual(response.headers.getSetCookie(), ["a=1; Path=/", "b=2; Path=/"]);
  assert.equal(response.headers.get("cache-control"), "no-store");
  const [record] = reached("/api/v1/orgs/plain");
  assert.equal(record.body, body);
  assert.equal(record.headers["content-length"], String(body.length));
  for (const [name, value] of [["cookie", "glowlabs_session=s"], ["x-csrf-token", "t"], ["idempotency-key", "k-1"]]) {
    assert.equal(record.headers[name], value);
  }
  // The client address reaches the API for its rate limits, unchanged.
  assert.equal(record.headers["x-forwarded-for"], "10.0.0.1");
  const exact = await call("POST", ["v1", "orgs", "exact"], { body: "x".repeat(JSON_LIMIT) });
  assert.equal(exact.status, 200, "a body of exactly the limit is accepted");
});

test("a 429 keeps its Retry-After, so the public pages can say how long to wait", async () => {
  const response = await call("POST", ["v1", "meta", "client-link", "inspect"], { body: "{}", headers: { "content-type": "application/json" } });
  assert.equal(response.status, 429);
  assert.equal(response.headers.get("retry-after"), "37");
  assert.equal((await response.json()).error.code, "rate_limited");
});

test("GET keeps its query and the answer is streamed with only the allowed headers", async () => {
  const response = await call("GET", ["v1", "download", "x"], { search: "?a=1&b=two" });
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "first-second");
  assert.equal(response.headers.get("content-disposition"), 'attachment; filename="a.bin"');
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
  assert.equal(response.headers.get("x-internal"), null);
  assert.equal(reached("/api/v1/download/x")[0].url, "/api/v1/download/x?a=1&b=two");
  assert.equal(reached("/api/v1/download/x")[0].headers["x-forwarded-for"], undefined, "none is invented");
});

test("a 303 redirect is passed through, not followed, with its query and Location", async () => {
  const response = await call("GET", ["v1", "meta", "oauth", "callback"], { search: "?code=abc&state=xyz" });
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("location"), "http://127.0.0.1:3100/brands/b1?instagram=connected");
  assert.equal(reached("/api/v1/meta/oauth/callback").length, 1, "the proxy must not follow the redirect");
  assert.equal(reached("/api/v1/meta/oauth/callback")[0].url, "/api/v1/meta/oauth/callback?code=abc&state=xyz");
  assert.match(response.headers.get("set-cookie") ?? "", /c=3/);
});

test("an HTML page from the API passes through as HTML", async () => {
  const response = await call("GET", ["v1", "meta", "mock", "dialog"], { search: "?state=s" });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html/);
  assert.equal(response.headers.get("content-security-policy"), "default-src 'none'");
  assert.match(await response.text(), /This is not Meta/);
});

test("a silent API gives 504 and an unreachable one 502, without hanging", async () => {
  const started = Date.now();
  const slow = await call("POST", ["v1", "hang"], { body: "{}" });
  assert.equal(slow.status, 504);
  assert.equal(await errorCode(slow), "api_timeout");
  const slowUpload = await call("POST", ["v1", "hang", "assets"], { body: chunked(2, 16) });
  assert.equal(slowUpload.status, 504);
  assert.ok(Date.now() - started < 5000);

  const closed = http.createServer();
  await new Promise((resolve) => closed.listen(0, "127.0.0.1", resolve));
  const port = closed.address().port;
  await new Promise((resolve) => closed.close(resolve));
  const offline = loadRoute({ GLOWLABS_API_PORT: String(port) });
  process.env.GLOWLABS_API_PORT = String(api.address().port);
  for (const [segments, body] of [[["v1", "orgs", "x"], "{}"], [["v1", "x", "assets"], chunked(2, 16)]]) {
    const response = await call("POST", segments, { body, using: offline });
    assert.equal(response.status, 502);
    assert.equal(await errorCode(response), "api_unavailable");
  }
});

test("a client that disconnects mid-upload frees the API connection", async () => {
  const controller = new AbortController();
  const state = {};
  const stalled = new ReadableStream({
    pull(c) {
      if (state.sent) return new Promise(() => {}); // the client stops sending
      state.sent = 1;
      c.enqueue(new Uint8Array(16).fill(97));
    },
    cancel() { state.cancelled = true; },
  });
  const pending = call("POST", ["v1", "gone", "assets"], { body: stalled, signal: controller.signal });
  await settle();
  controller.abort();
  const response = await pending;
  assert.equal(response.status, 502);
  await settle();
  const [record] = reached("/api/v1/gone/assets");
  assert.ok(record.closed && !record.complete, "the API connection must be closed");
});

test("the client-link cookie (Path=/api/v1/meta) is returned intact and sent back to the API", async () => {
  const started = await call("POST", ["v1", "meta", "client-link", "start"], {
    headers: { "content-type": "application/json", origin: "http://127.0.0.1:3100" },
    body: JSON.stringify({ token: "t".repeat(12) }),
  });
  assert.equal(started.status, 200);
  assert.deepEqual(started.headers.getSetCookie(), [
    "glowlabs_connect=tok123; Max-Age=3600; Path=/api/v1/meta; HttpOnly; SameSite=lax",
  ]);
  // No session is needed: the request carries only the client-link cookie.
  const result = await call("GET", ["v1", "meta", "client-link", "result"], {
    headers: { cookie: "glowlabs_connect=tok123" },
  });
  assert.deepEqual(await result.json(), { cookie: "glowlabs_connect=tok123" });
  const [record] = reached("/api/v1/meta/client-link/start");
  assert.equal(JSON.parse(record.body).token, "t".repeat(12));
});
