// Simulated failures and brief detection (pure logic, no browser). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import { asBrief, isSimulatedFailure } from "../src/lib/brief.ts";

test("a provider error of the fake provider is a simulated failure", () => {
  assert.equal(isSimulatedFailure({ error: { code: "auth_required", provider: "fake" }, input: {} }), true);
  assert.equal(isSimulatedFailure({ error: { code: "rate_limited", provider: "fake" }, input: {} }), true);
});

test("the same error of any other provider stays actionable", () => {
  assert.equal(isSimulatedFailure({ error: { code: "auth_required", provider: "claude_code" }, input: {} }), false);
  // Even if fake controls were present, a named real provider wins.
  const job = { error: { code: "auth_required", provider: "claude_code" }, input: { fake_behavior: "auth_required" } };
  assert.equal(isSimulatedFailure(job), false);
});

test("a job recorded before the provider was stored: fake controls mark it as simulated", () => {
  assert.equal(isSimulatedFailure({ error: { code: "auth_required" }, input: { fake_behavior: "auth_required" } }), true);
  assert.equal(isSimulatedFailure({ error: { code: "auth_required" }, input: {} }), false);
});

test("errors that are not the provider's answer are never called simulated", () => {
  assert.equal(isSimulatedFailure({ error: { code: "attempt_timeout", provider: "fake" }, input: {} }), false);
  assert.equal(isSimulatedFailure({ error: { code: "brand_not_found" }, input: { fake_behavior: "ok" } }), false);
  assert.equal(isSimulatedFailure({ error: null, input: { fake_behavior: "ok" } }), false);
});

test("only an evidence_brief.v1 result with the expected parts is rendered as a brief", () => {
  const brief = {
    goal: {}, evidence: { observations: [] }, analysis: { hypotheses: [] },
    brief: { beats: [], hook: {}, cta: {}, evaluation: { primary: {} } },
  };
  assert.equal(asBrief("evidence_brief.v1", brief), brief);
  assert.equal(asBrief("structured_summary.v1", brief), null);
  assert.equal(asBrief("evidence_brief.v1", { ...brief, brief: { beats: [] } }), null);
  assert.equal(asBrief("evidence_brief.v1", null), null);
});
