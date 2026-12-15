// Pure logic of the agency's decision on a client's connection replacement, and the catalogs it needs.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  REPLACEMENT_ERRORS, deletionScope, proposedUsernames, refusalChangesState, replacementErrorKey, replacementExpired, showReplacement,
} from "../src/lib/instagram-replacement.ts";

const catalog = (locale) => JSON.parse(readFileSync(new URL(`../src/i18n/messages/${locale}.json`, import.meta.url), "utf8"));

const replacement = {
  id: "11111111-1111-4111-8111-111111111111", requested_at: "2026-12-15T10:00:00Z", expires_at: "2026-12-18T10:00:00Z",
  invitation_id: "22222222-2222-4222-8222-222222222222",
  proposed_accounts: [{ id: "1", username: "cafe.nuevo" }, { id: "2", username: "cafe.eventos" }],
  needs_account_choice: true, current_username: "cafe.lumen.demo", current_status: "connected",
  media_to_delete: 12, imports_to_delete: 1,
};

test("every refusal of approve and reject has a sentence in both languages", () => {
  for (const locale of ["en", "es"]) {
    const messages = catalog(locale);
    for (const code of REPLACEMENT_ERRORS) assert.ok(messages.errors[code], `${locale}: errors.${code}`);
    for (const key of [
      "title", "intro", "current", "proposed", "requestedAt", "expiresAt", "warning", "warningNothing", "approve", "reject",
      "confirmBody", "approveConfirm", "approvedStatus", "rejectedStatus",
    ]) assert.ok(messages.instagramReplacement[key], `${locale}: instagramReplacement.${key}`);
    for (const key of ["rateLimited", "rateLimitedLink", "waitAbout", "waitLater", "wait_s", "wait_min", "wait_h", "retry"]) {
      assert.ok(messages.connect[key], `${locale}: connect.${key}`);
    }
  }
});

test("a refusal maps to its sentence; other codes do not, and only known refusals mean 'look again'", () => {
  assert.equal(replacementErrorKey("instagram_import_active"), "errors.instagram_import_active");
  assert.equal(replacementErrorKey("replacement_expired"), "errors.replacement_expired");
  assert.equal(replacementErrorKey("connection_changed"), "errors.connection_changed");
  assert.equal(replacementErrorKey("replacement_not_pending"), "errors.replacement_not_pending");
  assert.equal(replacementErrorKey("forbidden"), null);
  assert.equal(replacementErrorKey("__proto__"), null);
  assert.equal(replacementErrorKey(undefined), null);
  assert.equal(refusalChangesState("connection_changed"), true);
  assert.equal(refusalChangesState("network"), false);
});

test("the warning counts are the server's, never negative, and zero means nothing is deleted", () => {
  assert.deepEqual(deletionScope(replacement), { media: 12, imports: 1, anything: true });
  assert.deepEqual(deletionScope({ media_to_delete: 0, imports_to_delete: 0 }), { media: 0, imports: 0, anything: false });
  assert.deepEqual(deletionScope({ media_to_delete: 0, imports_to_delete: 2 }), { media: 0, imports: 2, anything: true });
  assert.deepEqual(deletionScope({ media_to_delete: -5, imports_to_delete: 0 }), { media: 0, imports: 0, anything: false });
});

test("the panel needs the permission and a replacement; usernames keep the server's order", () => {
  assert.equal(showReplacement(replacement, true), true);
  assert.equal(showReplacement(replacement, false), false);
  assert.equal(showReplacement(null, true), false);
  assert.equal(showReplacement(undefined, true), false);
  assert.deepEqual(proposedUsernames(replacement), ["cafe.nuevo", "cafe.eventos"]);
});

test("a replacement is expired from its expiry instant on", () => {
  const at = Date.parse(replacement.expires_at);
  assert.equal(replacementExpired(replacement, at - 1), false);
  assert.equal(replacementExpired(replacement, at), true);
  assert.equal(replacementExpired(replacement, at + 1000), true);
});
