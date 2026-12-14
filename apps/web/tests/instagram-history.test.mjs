// Pure logic of the history import and the client connection links. Node strips the types.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  EXPIRY_CHOICES_HOURS, GAP_CODES, IMPORT_STATUSES, LINK_OUTCOMES, LINK_STATUSES, PAUSE_REASONS, canResume, expiryHours,
  gapKey, gapLines, hasMoreMedia, importIsActive, importPercent, importStatusKey, linkCanRevoke, linkOutcomeKey,
  linkStatusKey, needsReauthorization, parseMaxItems, pauseReasonKey, startBody, unavailableReasonKey, unavailableRows,
} from "../src/lib/instagram-history.ts";
import { RESULT_OUTCOMES } from "../src/lib/client-link.ts";

const catalog = (locale) => JSON.parse(readFileSync(new URL(`../src/i18n/messages/${locale}.json`, import.meta.url), "utf8"));

test("every status, pause reason, gap code, link status and outcome has a sentence in both catalogs", () => {
  for (const locale of ["en", "es"]) {
    const messages = catalog(locale);
    const check = (section, codes) => {
      for (const code of codes) assert.ok(messages[section]?.[code], `${locale}: ${section}.${code}`);
    };
    check("instagramImportStatus", IMPORT_STATUSES);
    check("instagramPause", PAUSE_REASONS);
    check("instagramGaps", GAP_CODES);
    check("instagramLinkStatus", LINK_STATUSES);
    check("instagramLinkOutcomes", LINK_OUTCOMES);
    check("connectResult", RESULT_OUTCOMES);
    check("instagramUnavailable", ["not_returned_by_api", "permission_not_granted", "not_supported_for_media_type", "request_failed"]);
    for (const hours of EXPIRY_CHOICES_HOURS) assert.ok(messages.instagramLink[`expiry${hours}`], `${locale}: expiry${hours}`);
  }
});

test("the public result outcomes cover every outcome the agency list can show", () => {
  for (const outcome of LINK_OUTCOMES) assert.ok(RESULT_OUTCOMES.includes(outcome), outcome);
  assert.ok(RESULT_OUTCOMES.includes("none"));
});

test("known codes map to keys; an unknown code gives null so the code itself is shown", () => {
  assert.equal(importStatusKey("waiting"), "instagramImportStatus.waiting");
  assert.equal(importStatusKey("exploded"), null);
  assert.equal(importStatusKey(null), null);
  assert.equal(pauseReasonKey("item_limit"), "instagramPause.item_limit");
  assert.equal(pauseReasonKey("__proto__"), null);
  assert.equal(gapKey("provider_count_mismatch"), "instagramGaps.provider_count_mismatch");
  assert.equal(gapKey("new_gap"), null);
  assert.equal(linkStatusKey("revoked"), "instagramLinkStatus.revoked");
  assert.equal(linkOutcomeKey("link_used"), "instagramLinkOutcomes.link_used");
  assert.equal(linkOutcomeKey("constructor"), null);
  assert.equal(unavailableReasonKey("permission_not_granted"), "instagramUnavailable.permission_not_granted");
  assert.equal(unavailableReasonKey("odd"), null);
});

test("an import is active while queued, running or waiting, and only then is it polled", () => {
  for (const status of ["queued", "running", "waiting"]) assert.equal(importIsActive(status), true);
  for (const status of ["paused", "completed", "cancelled", "failed", null, undefined]) assert.equal(importIsActive(status), false);
});

test("progress is a clamped whole percent and null when the provider count is unknown", () => {
  assert.equal(importPercent({ progress_percent: 37, status: "running", exhausted: false }), 37);
  assert.equal(importPercent({ progress_percent: 140, status: "running", exhausted: false }), 100);
  assert.equal(importPercent({ progress_percent: -3, status: "running", exhausted: false }), 0);
  assert.equal(importPercent({ progress_percent: null, status: "running", exhausted: false }), null);
  assert.equal(importPercent({ progress_percent: null, status: "completed", exhausted: true }), 100);
});

test("resume needs the server's resumable flag and no active import", () => {
  assert.equal(canResume({ resumable: true, status: "paused" }), true);
  assert.equal(canResume({ resumable: true, status: "running" }), false);
  assert.equal(canResume({ resumable: false, status: "completed" }), false);
  assert.equal(canResume(null), false);
});

test("a failed import with a rejected token asks to authorize again", () => {
  assert.equal(needsReauthorization({ status: "failed", error_code: "meta_token_invalid" }), true);
  assert.equal(needsReauthorization({ status: "failed", error_code: "meta_unavailable" }), false);
  assert.equal(needsReauthorization({ status: "paused", error_code: "meta_token_invalid" }), false);
});

test("max items is optional and a whole number from 1 to 10000", () => {
  assert.deepEqual(parseMaxItems(""), { ok: true, value: undefined });
  assert.deepEqual(parseMaxItems("  "), { ok: true, value: undefined });
  assert.deepEqual(parseMaxItems("50"), { ok: true, value: 50 });
  assert.deepEqual(parseMaxItems("10000"), { ok: true, value: 10000 });
  for (const bad of ["0", "10001", "-5", "1.5", "12a", "1e3", "999999999"]) assert.deepEqual(parseMaxItems(bad), { ok: false }, bad);
  assert.deepEqual(startBody(undefined), {});
  assert.deepEqual(startBody(50), { max_items: 50 });
});

test("coverage gaps give one line per code; unavailable rows keep their counts", () => {
  const lines = gapLines({ gaps: [{ code: "provider_count_mismatch", count: 3 }, { code: "brand_new_code", count: null }] });
  assert.deepEqual(lines, [
    { code: "provider_count_mismatch", count: 3, key: "instagramGaps.provider_count_mismatch" },
    { code: "brand_new_code", count: null, key: null },
  ]);
  assert.deepEqual(gapLines(null), []);
  const rows = unavailableRows({ unavailable: [{ metric: "reach", reason: "permission_not_granted", count: 0 }, { metric: "views", reason: "x", count: null }] });
  assert.deepEqual(rows, [{ metric: "reach", reason: "permission_not_granted", count: 0 }]);
});

test("only a pending link can be revoked; the expiry choice falls back to 72 hours", () => {
  assert.equal(linkCanRevoke({ status: "pending" }), true);
  for (const status of ["used", "expired", "revoked"]) assert.equal(linkCanRevoke({ status }), false);
  assert.equal(expiryHours("24"), 24);
  assert.equal(expiryHours("168"), 168);
  assert.equal(expiryHours("5"), 72);
  assert.equal(expiryHours("abc"), 72);
});

test("Show more is offered while the list is shorter than the total", () => {
  assert.equal(hasMoreMedia(25, 137), true);
  assert.equal(hasMoreMedia(137, 137), false);
  assert.equal(hasMoreMedia(0, 0), false);
  assert.equal(hasMoreMedia(25, undefined), false);
});
