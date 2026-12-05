// Pure logic of the simulated conversations section. Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  DEFAULT_FORM, buildPayload, denialKey, isDuplicate, needsPolling, newEventIds, newestFirst, outcomeKey, parseAgeHours,
} from "../src/lib/conversations.ts";

const ids = { externalEventId: "evt-1", commentId: "c-1" };

test("the default form builds the documented payload", () => {
  assert.deepEqual(buildPayload(DEFAULT_FORM, ids), {
    external_event_id: "evt-1",
    post_id: "post-demo-1",
    comment_id: "c-1",
    author_id: "user-ana.cliente",
    author_username: "ana.cliente",
    text: "What is the PRICE?",
    eligibility: { messaging_enabled: true, comment_age_hours: 1, commenter_is_account: false },
  });
});

test("the checkbox and the age go into the stated eligibility; text is trimmed", () => {
  const payload = buildPayload({ username: " bea ", text: " hi ", messagingEnabled: false, ageHours: "2,5" }, ids);
  assert.equal(payload.author_id, "user-bea");
  assert.equal(payload.text, "hi");
  assert.deepEqual(payload.eligibility, { messaging_enabled: false, comment_age_hours: 2.5, commenter_is_account: false });
});

test("an invalid form builds no payload", () => {
  assert.equal(buildPayload({ ...DEFAULT_FORM, username: " " }, ids), null);
  assert.equal(buildPayload({ ...DEFAULT_FORM, text: "" }, ids), null);
  assert.equal(buildPayload({ ...DEFAULT_FORM, ageHours: "-1" }, ids), null);
  assert.equal(buildPayload({ ...DEFAULT_FORM, ageHours: "abc" }, ids), null);
  assert.equal(parseAgeHours(""), null);
  assert.equal(parseAgeHours("0"), 0);
});

test("generated ids have the expected prefixes and differ between calls", () => {
  const a = newEventIds();
  const b = newEventIds();
  assert.match(a.externalEventId, /^evt-[a-z0-9]+$/);
  assert.match(a.commentId, /^c-[a-z0-9]+$/);
  assert.notEqual(a.externalEventId, b.externalEventId);
  assert.deepEqual(newEventIds(() => "x"), { externalEventId: "evt-x", commentId: "c-x" });
});

test("outcome and denial labels map to catalog keys", () => {
  assert.equal(outcomeKey(null), "conversationOutcomes.pending");
  assert.equal(outcomeKey(undefined), "conversationOutcomes.pending");
  assert.equal(outcomeKey("reply_intended"), "conversationOutcomes.reply_intended");
  assert.equal(denialKey("comment_too_old"), "denialReasons.comment_too_old");
  assert.equal(denialKey("something_new"), "denialReasons.unknown");
  assert.equal(denialKey(null), "denialReasons.unknown");
});

test("polling is needed only while an event has no outcome", () => {
  assert.equal(needsPolling(null), false);
  assert.equal(needsPolling([]), false);
  assert.equal(needsPolling([{ outcome: "no_match" }]), false);
  assert.equal(needsPolling([{ outcome: "no_match" }, { outcome: null }]), true);
});

test("events are listed newest first and the input is untouched", () => {
  const input = [{ created_at: "2026-12-01T10:00:00Z", n: 1 }, { created_at: "2026-12-02T10:00:00Z", n: 2 }];
  assert.deepEqual(newestFirst(input).map((e) => e.n), [2, 1]);
  assert.deepEqual(input.map((e) => e.n), [1, 2]);
});

test("only an explicit duplicate flag counts as already received", () => {
  assert.equal(isDuplicate({ duplicate: true }), true);
  assert.equal(isDuplicate({ duplicate: false }), false);
  assert.equal(isDuplicate({}), false);
});
