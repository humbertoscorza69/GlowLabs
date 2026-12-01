// Unit selection for the goals form (pure logic, no browser). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import { reconcileUnit, unitsFor } from "../src/lib/goal-rules.ts";

const ALL = ["count", "percent", "currency", "ratio"];
const RULES = {
  units_for_metric: { engagement_rate: ["percent", "ratio"], revenue: ["currency"], followers: ALL },
  metrics_for_goal_type: {},
  sources_for_metric: {},
};

test("engagement rate does not offer count", () => {
  assert.deepEqual(unitsFor(RULES, "engagement_rate", ALL), ["percent", "ratio"]);
});

test("a metric without restrictions offers every unit", () => {
  assert.deepEqual(unitsFor(RULES, "followers", ALL), ALL);
});

test("without rules every unit is offered", () => {
  assert.deepEqual(unitsFor(null, "engagement_rate", ALL), ALL);
  assert.deepEqual(unitsFor(RULES, "unknown_metric", ALL), ALL);
});

test("an incompatible unit switches to the first allowed one", () => {
  assert.equal(reconcileUnit(RULES, "engagement_rate", "count", ALL), "percent");
  assert.equal(reconcileUnit(RULES, "revenue", "percent", ALL), "currency");
});

test("a valid unit is kept, including when editing a stored goal", () => {
  assert.equal(reconcileUnit(RULES, "engagement_rate", "ratio", ALL), "ratio");
  assert.equal(reconcileUnit(RULES, "followers", "count", ALL), "count");
  assert.equal(reconcileUnit(null, "engagement_rate", "count", ALL), "count");
});
