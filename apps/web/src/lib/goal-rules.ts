/** Goal rules published by the API (GET /goal-rules). Pure helpers, no I/O: the
 * form uses them to offer only valid choices; the server still validates. */

export interface GoalRules {
  units_for_metric: Record<string, string[]>;
  metrics_for_goal_type: Record<string, string[]>;
  sources_for_metric: Record<string, string[]>;
}

/** Units to offer for a metric. Without rules (not loaded, failed, unknown
 * metric) nothing is offered: the form must not guess, and blocks saving. */
export function unitsFor(rules: GoalRules | null, metric: string): string[] {
  return rules?.units_for_metric[metric] ?? [];
}

/** Keeps the unit when the metric allows it, otherwise the first allowed unit.
 * Without rules the unit is left as it is (nothing can be saved meanwhile). */
export function reconcileUnit(rules: GoalRules | null, metric: string, unit: string): string {
  const options = unitsFor(rules, metric);
  return options.length === 0 || options.includes(unit) ? unit : options[0];
}

/** Unit and currency that fit the metric: an incompatible unit is replaced and
 * a currency is dropped as soon as the unit is not money. */
export function reconcileUnitAndCurrency<T extends { metric: string; unit: string; currency: string }>(
  rules: GoalRules | null,
  form: T,
): T {
  const unit = reconcileUnit(rules, form.metric, form.unit);
  const currency = unit === "currency" ? form.currency : "";
  return unit === form.unit && currency === form.currency ? form : { ...form, unit, currency };
}

/** True when the form's unit may be saved for its metric under the loaded rules. */
export function unitAllowed(rules: GoalRules | null, metric: string, unit: string): boolean {
  return unitsFor(rules, metric).includes(unit);
}
