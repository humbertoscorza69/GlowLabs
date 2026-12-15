// Pure logic of the public client connection pages. Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canTryAgain, isConnected, isLinkRateLimited, isPublicPath, isRateLimited, linkView, linkViewKey, outcomeFromSearch,
  parseRetryAfter, resultKey, shownAccounts, shownOutcome, tokenFromHash, viewForStartError, waitParts,
} from "../src/lib/client-link.ts";

const TOKEN = "Abc_def-GHI0123456789xyzABCDEFGHIJKLMNOPQ";

test("the token is read from the fragment, with or without the hash sign, and nothing else is accepted", () => {
  assert.equal(tokenFromHash(`#${TOKEN}`), TOKEN);
  assert.equal(tokenFromHash(TOKEN), TOKEN);
  for (const bad of ["", "#", "#short", `#${TOKEN}?x=1`, `#${TOKEN}&y`, "#" + "a".repeat(201), "#<script>alert(1)</script>aaaaaaaaaaaaaaaa", null, undefined]) {
    assert.equal(tokenFromHash(bad), null, String(bad));
  }
});

test("an inspected link leads to one screen; unknown or missing answers are invalid", () => {
  assert.equal(linkView({ status: "pending", mode: "mock" }), "ready");
  assert.equal(linkView({ status: "pending", mode: "live" }), "ready");
  assert.equal(linkView({ status: "pending", mode: null }), "not_configured");
  for (const status of ["expired", "revoked", "used", "invalid"]) assert.equal(linkView({ status, mode: "mock" }), status === "invalid" ? "invalid" : status);
  assert.equal(linkView({ status: "surprise" }), "invalid");
  assert.equal(linkView(null), "invalid");
  assert.equal(linkViewKey("not_configured"), "connect.notConfigured");
  assert.equal(linkViewKey("revoked"), "connect.revoked");
});

test("a refused start maps to its screen; other errors stay errors", () => {
  assert.equal(viewForStartError("invitation_expired"), "expired");
  assert.equal(viewForStartError("invitation_revoked"), "revoked");
  assert.equal(viewForStartError("invitation_used"), "used");
  assert.equal(viewForStartError("invitation_not_found"), "invalid");
  assert.equal(viewForStartError("meta_not_configured"), "not_configured");
  assert.equal(viewForStartError("network"), null);
  assert.equal(viewForStartError(undefined), null);
});

test("result outcomes map to keys; an unknown word has no key", () => {
  for (const outcome of ["connected", "choose_account", "denied", "expired_state", "invalid_state", "link_revoked", "link_expired", "link_used", "missing_permission", "no_account", "failed", "none"]) {
    assert.equal(resultKey(outcome), `connectResult.${outcome}`);
  }
  assert.equal(resultKey("<b>x</b>"), null);
  assert.equal(resultKey(null), null);
});

test("the outcome in the address is only a clean word, and the server's answer wins", () => {
  assert.equal(outcomeFromSearch("?outcome=denied"), "denied");
  assert.equal(outcomeFromSearch("?outcome=<script>"), null);
  assert.equal(outcomeFromSearch("?other=1"), null);
  assert.equal(outcomeFromSearch(""), null);
  assert.equal(shownOutcome({ outcome: "none" }, "connected"), "none");
  assert.equal(shownOutcome(null, "denied"), "denied");
  assert.equal(shownOutcome(null, null), null);
});

test("connected needs a username from the server; retry only when the link is still pending", () => {
  assert.equal(isConnected({ outcome: "connected", username: "cafe.lumen.demo" }), true);
  assert.equal(isConnected({ outcome: "connected", username: null }), false);
  assert.equal(isConnected({ outcome: "denied", username: "x" }), false);
  assert.equal(canTryAgain({ can_retry: true }), true);
  assert.equal(canTryAgain({ can_retry: false }), false);
  assert.equal(canTryAgain({}), false);
});

test("the connect pages are public and nothing else is", () => {
  for (const path of ["/connect", "/connect/result"]) assert.equal(isPublicPath(path), true, path);
  for (const path of ["/", "/login", "/brands", "/connected", "/connectx/result", "/brands/connect", "", null]) {
    assert.equal(isPublicPath(path), false, String(path));
  }
});

test("the three new outcomes have keys, and a refused callback shows as rate limited only when nothing else is known", () => {
  for (const outcome of ["awaiting_approval", "not_approved", "rate_limited"]) assert.equal(resultKey(outcome), `connectResult.${outcome}`);
  assert.equal(shownOutcome({ outcome: "none" }, "rate_limited"), "rate_limited");
  assert.equal(shownOutcome({ outcome: "pending" }, "rate_limited"), "rate_limited");
  // The server's answer wins over the address when it says something real.
  assert.equal(shownOutcome({ outcome: "connected" }, "rate_limited"), "connected");
  assert.equal(shownOutcome({ outcome: "none" }, "denied"), "none");
  assert.equal(shownOutcome(null, "rate_limited"), "rate_limited");
});

test("a waiting replacement names only what the server returned for this browser", () => {
  assert.deepEqual(shownAccounts({ outcome: "awaiting_approval", username: "cafe.nuevo" }), ["cafe.nuevo"]);
  assert.deepEqual(shownAccounts({ outcome: "awaiting_approval", accounts: ["a", "b"], username: null }), ["a", "b"]);
  assert.deepEqual(shownAccounts({ outcome: "awaiting_approval" }), []);
  assert.deepEqual(shownAccounts({ outcome: "choose_account", accounts: ["a"] }), ["a"]);
  assert.deepEqual(shownAccounts({ outcome: "not_approved", accounts: ["a"], username: "x" }), []);
  assert.deepEqual(shownAccounts(null), []);
});

test("Retry-After is read as whole seconds or ignored, and the wait is rounded up to a readable unit", () => {
  assert.equal(parseRetryAfter("37"), 37);
  assert.equal(parseRetryAfter(" 5 "), 5);
  assert.equal(parseRetryAfter("0"), 1);
  for (const bad of [null, undefined, "", "soon", "-3", "1.5", "Wed, 21 Oct 2026 07:28:00 GMT", "99999999"]) assert.equal(parseRetryAfter(bad), null, String(bad));
  assert.equal(waitParts(null), null);
  assert.equal(waitParts(0), null);
  assert.deepEqual(waitParts(1), { n: 1, unit: "s" });
  assert.deepEqual(waitParts(60), { n: 60, unit: "s" });
  assert.deepEqual(waitParts(61), { n: 2, unit: "min" });
  assert.deepEqual(waitParts(3600), { n: 60, unit: "min" });
  assert.deepEqual(waitParts(3601), { n: 2, unit: "h" });
});

test("only the API's own 429 is a rate limit; the per-link cap is told apart by its detail code", () => {
  assert.equal(isRateLimited({ status: 429, code: "rate_limited" }), true);
  assert.equal(isRateLimited({ status: 429, code: "other" }), false);
  assert.equal(isRateLimited({ status: 409, code: "rate_limited" }), false);
  assert.equal(isRateLimited(null), false);
  assert.equal(isLinkRateLimited([{ field: "token", code: "link_rate_limited" }]), true);
  assert.equal(isLinkRateLimited([]), false);
  assert.equal(isLinkRateLimited(undefined), false);
});
