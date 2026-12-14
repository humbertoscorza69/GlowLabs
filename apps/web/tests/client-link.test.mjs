// Pure logic of the public client connection pages. Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canTryAgain, isConnected, isPublicPath, linkView, linkViewKey, outcomeFromSearch, resultKey, shownOutcome, tokenFromHash,
  viewForStartError,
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
