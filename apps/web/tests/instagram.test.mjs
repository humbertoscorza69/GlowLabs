// Pure logic of the read-only Instagram section. Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  OUTCOMES, authorizationTarget, canStartConnect, errorKey, expiryLabel, metricCell, outcomeKey, profileCell, reasonKey, safeLink,
  syncIsActive, truncate,
} from "../src/lib/instagram.ts";

test("every known outcome maps to its own message; unknown ones to a generic one", () => {
  for (const outcome of OUTCOMES) assert.equal(outcomeKey(outcome), `instagramOutcomes.${outcome}`);
  assert.equal(outcomeKey("<script>alert(1)</script>"), "instagramOutcomes.unknown");
  assert.equal(outcomeKey("__proto__"), "instagramOutcomes.unknown");
  assert.equal(outcomeKey(null), null);
  assert.equal(outcomeKey(""), null);
});

test("sync error codes are translated only when known", () => {
  assert.equal(errorKey("meta_rate_limited"), "instagramErrors.meta_rate_limited");
  assert.equal(errorKey("something_else"), null);
  assert.equal(errorKey(null), null);
});

test("reasons fall back to a generic label", () => {
  assert.equal(reasonKey("permission_not_granted"), "instagramUnavailable.permission_not_granted");
  assert.equal(reasonKey("weird"), "instagramUnavailable.unknown");
  assert.equal(reasonKey(undefined), "instagramUnavailable.unknown");
});

test("a metric is a number or a reason, and null is never turned into 0", () => {
  const media = { metrics: { like_count: 0, reach: null, saved: 12 }, unavailable: { reach: "permission_not_granted" } };
  assert.deepEqual(metricCell(media, "like_count"), { kind: "value", value: 0 });
  assert.deepEqual(metricCell(media, "saved"), { kind: "value", value: 12 });
  assert.deepEqual(metricCell(media, "reach"), { kind: "unavailable", reason: "permission_not_granted" });
  assert.deepEqual(metricCell(media, "views"), { kind: "unavailable", reason: "not_returned_by_api" });
});

test("profile counts: a null count is unavailable with its reason", () => {
  const profile = { followers_count: 1840, follows_count: null, unavailable: { follows_count: "not_returned_by_api" } };
  assert.deepEqual(profileCell(profile, "followers_count"), { kind: "value", value: 1840 });
  assert.deepEqual(profileCell(profile, "follows_count"), { kind: "unavailable", reason: "not_returned_by_api" });
  assert.deepEqual(profileCell(profile, "media_count"), { kind: "unavailable", reason: "not_returned_by_api" });
  assert.deepEqual(profileCell(null, "media_count"), { kind: "unavailable", reason: "not_returned_by_api" });
});

test("expiry label: date, never, or unknown", () => {
  assert.deepEqual(expiryLabel({ token_expires_at: "2027-01-01T00:00:00Z", token_expiry_known: true }),
    { key: "instagram.expiresOn", date: "2027-01-01T00:00:00Z" });
  assert.deepEqual(expiryLabel({ token_expires_at: null, token_expiry_known: true }),
    { key: "instagram.neverExpires", date: null });
  assert.deepEqual(expiryLabel({ token_expires_at: null, token_expiry_known: false }),
    { key: "instagram.expiryUnknown", date: null });
});

test("connect is offered only when there is no usable connection", () => {
  for (const status of ["not_connected", "disconnected", "reauthorization_required"]) assert.equal(canStartConnect(status), true);
  for (const status of ["connected", "needs_account_choice"]) assert.equal(canStartConnect(status), false);
});

test("a sync is active until its job ends", () => {
  for (const status of ["queued", "running", "retry_wait", "cancel_requested"]) assert.equal(syncIsActive(status), true);
  for (const status of ["succeeded", "failed", "cancelled", "dead_letter", null]) assert.equal(syncIsActive(status), false);
});

test("captions are truncated and only http(s) permalinks become links", () => {
  assert.equal(truncate("short", 10), "short");
  assert.equal(truncate("x".repeat(100), 10).length, 10);
  assert.ok(truncate("x".repeat(100), 10).endsWith("…"));
  assert.equal(truncate(null), "");
  assert.equal(safeLink("https://www.instagram.com/p/abc/"), "https://www.instagram.com/p/abc/");
  assert.equal(safeLink("javascript:alert(1)"), null);
  assert.equal(safeLink(null), null);
});

test("the browser is only sent to a same-origin path or an http(s) URL", () => {
  assert.equal(authorizationTarget("/api/v1/meta/mock/dialog?state=s"), "/api/v1/meta/mock/dialog?state=s");
  assert.equal(authorizationTarget("https://www.facebook.com/dialog/oauth?x=1"), "https://www.facebook.com/dialog/oauth?x=1");
  assert.equal(authorizationTarget("//evil.example/x"), null);
  assert.equal(authorizationTarget("javascript:alert(1)"), null);
  assert.equal(authorizationTarget(""), null);
});
