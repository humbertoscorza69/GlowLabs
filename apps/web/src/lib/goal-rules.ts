/** Goal rules published by the API (GET /goal-rules). Pure helpers, no I/O: the
 * form uses them to offer only valid choices; the server still validates. */

export interface GoalRules {
  units_for_metric: Record<string, string[]>;
  metrics_for_goal_type: Record<string, string[]>;
  sources_for_metric: Record<string, string[]>;
}

/** Units to offer for a metric. Without rules (not loaded, unknown metric) all units. */
export function unitsFor(rules: GoalRules | null, metric: string, allUnits: readonly string[]): string[] {
  const allowed = rules?.units_for_metric[metric];
  return allowed && allowed.length > 0 ? allowed : [...allUnits];
}

/** Keeps the unit when the metric allows it, otherwise the first allowed unit. */
export function reconcileUnit(
  rules: GoalRules | null,
  metric: string,
  unit: string,
  allUnits: readonly string[],
): string {
  const options = unitsFor(rules, metric, allUnits);
  return options.includes(unit) ? unit : options[0];
}
