import http from "node:http";
import { expect, test } from "@playwright/test";

/**
 * Body limits of the web proxy over real HTTP against the running web server
 * (review finding FND-R3). No session is needed: an oversized body must be
 * refused by the proxy before the API is asked anything. Bodies stay under
 * 2 MiB; nothing here tries to exhaust memory.
 */

const jsonLimit = Number(process.env.GLOWLABS_PROXY_JSON_MAX_BYTES ?? 0);
const uploadLimit = Number(process.env.GLOWLABS_UPLOAD_MAX_BYTES ?? 0);
const port = Number(process.env.GLOWLABS_WEB_PORT ?? "3100");

interface Answer {
  status: number;
  code: string | undefined;
}

/** Send headers and, optionally, `total` bytes in chunks without Content-Length.
 * The request is never completed: the answer has to come without it. */
function send(path: string, headers: Record<string, string>, chunkedBytes = 0): Promise<Answer> {
  return new Promise((resolve, reject) => {
    const request = http.request({ host: "127.0.0.1", port, path, method: "POST", headers }, (response) => {
      const parts: Buffer[] = [];
      response.on("data", (part: Buffer) => parts.push(part));
      response.on("end", () => {
        request.destroy();
        let code: string | undefined;
        try {
          code = JSON.parse(Buffer.concat(parts).toString("utf8")).error?.code;
        } catch {
          code = undefined;
        }
        resolve({ status: response.statusCode ?? 0, code });
      });
    });
    request.on("error", reject);
    request.setTimeout(20_000, () => request.destroy(new Error("no answer from the proxy")));
    request.flushHeaders();
    const chunk = Buffer.alloc(16 * 1024, 0x20);
    for (let sent = 0; sent < chunkedBytes; sent += chunk.length) request.write(chunk);
  });
}

test.describe("proxy body limits", () => {
  test.skip(
    jsonLimit === 0 || jsonLimit > 1024 * 1024 || uploadLimit === 0 || uploadLimit > 2 * 1024 * 1024,
    "limits of the running stack are not the test limits (scripts\\e2e.ps1)",
  );

  test("a declared oversize is refused before the body is sent", async () => {
    const over = String(jsonLimit + 1);
    for (const headers of [
      { "content-type": "application/json", "content-length": over },
      { "content-length": over }, // no Content-Type at all
      { "content-type": "text/plain", "content-length": over },
    ]) {
      expect(await send("/api/v1/auth/login", headers)).toEqual({ status: 413, code: "request_too_large" });
    }
    // A file declared as JSON gets the upload limit, not a way around it.
    const asJson = { "content-type": "application/json", "content-length": String(uploadLimit + 1) };
    expect(await send("/api/v1/orgs/x/brands/y/assets", asJson)).toEqual({ status: 413, code: "upload_too_large" });
    // Between the two limits a body is only acceptable on the upload endpoint.
    const between = { "content-type": "application/json", "content-length": String(jsonLimit + 1) };
    expect((await send("/api/v1/orgs/x/brands/y/assets", between)).status).not.toBe(413);
  });

  test("a chunked body without Content-Length is cut off at the limit", async () => {
    for (const headers of [{ "content-type": "application/json" }, {}] as Record<string, string>[]) {
      const answer = await send("/api/v1/auth/login", headers, jsonLimit + 32 * 1024);
      expect(answer).toEqual({ status: 413, code: "request_too_large" });
    }
  });

  test("requests within the limit still reach the API", async () => {
    const body = JSON.stringify({ email: "nobody@example.test", password: "x".repeat(32) });
    const answer = await new Promise<Answer>((resolve, reject) => {
      const request = http.request(
        { host: "127.0.0.1", port, path: "/api/v1/auth/login", method: "POST",
          headers: { "content-type": "application/json", "transfer-encoding": "chunked" } },
        (response) => {
          const parts: Buffer[] = [];
          response.on("data", (part: Buffer) => parts.push(part));
          response.on("end", () => resolve({
            status: response.statusCode ?? 0,
            code: JSON.parse(Buffer.concat(parts).toString("utf8")).error?.code,
          }));
        },
      );
      request.on("error", reject);
      request.end(body);
    });
    expect(answer.status).toBe(401); // the API answered, not the proxy
    expect(answer.code).not.toBe("request_too_large");
  });
});
