// Unit selection for the goals form (pure logic, no browser). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";
import { reconcileUnit, reconcileUnitAndCurrency, unitAllowed, unitsFor } from "../src/lib/goal-rules.ts";

const RULES = {
  units_for_metric: {
    engagement_rate: ["percent", "ratio"], revenue: ["currency"], reach: ["count"], followers: ["count"],
    custom: ["count", "percent", "currency", "ratio"],
  },
  metrics_for_goal_type: {},
  sources_for_metric: {},
};

test("engagement rate offers percent and ratio, never count", () => {
  assert.deepEqual(unitsFor(RULES, "engagement_rate"), ["percent", "ratio"]);
});

test("reach offers number only", () => {
  assert.deepEqual(unitsFor(RULES, "reach"), ["count"]);
});

test("without rules, or for an unknown metric, no unit is offered", () => {
  assert.deepEqual(unitsFor(null, "reach"), []);
  assert.deepEqual(unitsFor(RULES, "unknown_metric"), []);
  assert.equal(unitAllowed(null, "reach", "count"), false);
});

test("an incompatible unit switches to the first allowed one", () => {
  assert.equal(reconcileUnit(RULES, "engagement_rate", "count"), "percent");
  assert.equal(reconcileUnit(RULES, "revenue", "percent"), "currency");
});

test("a valid unit is kept, including when editing a stored goal", () => {
  assert.equal(reconcileUnit(RULES, "engagement_rate", "ratio"), "ratio");
  assert.equal(reconcileUnit(RULES, "followers", "count"), "count");
  assert.equal(reconcileUnit(null, "engagement_rate", "count"), "count");
});

test("revenue to reach drops the money unit and the currency", () => {
  const form = { metric: "reach", unit: "currency", currency: "EUR", name: "kept" };
  assert.deepEqual(reconcileUnitAndCurrency(RULES, form), { metric: "reach", unit: "count", currency: "", name: "kept" });
  assert.equal(unitAllowed(RULES, "reach", "currency"), false);
});

test("a stored goal whose unit no longer fits is corrected when the rules arrive", () => {
  const stored = { metric: "reach", unit: "currency", currency: "EUR" };
  assert.equal(reconcileUnitAndCurrency(null, stored), stored); // rules pending: untouched, saving blocked
  assert.deepEqual(reconcileUnitAndCurrency(RULES, stored), { metric: "reach", unit: "count", currency: "" });
});

test("a form that already fits is returned unchanged", () => {
  const form = { metric: "revenue", unit: "currency", currency: "EUR" };
  assert.equal(reconcileUnitAndCurrency(RULES, form), form);
  const custom = { metric: "custom", unit: "percent", currency: "EUR" };
  assert.deepEqual(reconcileUnitAndCurrency(RULES, custom), { metric: "custom", unit: "percent", currency: "" });
});
