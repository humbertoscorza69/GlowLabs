"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Goal, api } from "@/lib/api";
import { type GoalRules, reconcileUnitAndCurrency, unitAllowed, unitsFor } from "@/lib/goal-rules";

const GOAL_TYPES = ["awareness", "engagement", "audience_growth", "traffic", "leads", "sales", "retention", "other"];
const METRICS = [
  "reach", "impressions", "followers", "engagement_rate", "video_views", "profile_visits",
  "link_clicks", "leads", "conversions", "revenue", "custom",
];
const DATA_SOURCES = ["instagram_insights", "meta_ads", "web_analytics", "crm", "ecommerce", "manual", "other"];
const DIRECTIONS = ["increase", "decrease"];
const BASELINE_REASONS = ["not_measured_yet", "not_available"];
const EDIT_STATUSES = ["draft", "active", "achieved", "missed"];

type FormState = Record<string, string> & { metric: string; unit: string; currency: string };

const EMPTY: FormState = {
  name: "", goal_type: "awareness", metric: "reach", metric_label: "", data_source: "instagram_insights",
  unit: "count", currency: "", direction: "increase", baseline_value: "",
  baseline_null_reason: "not_measured_yet", target_value: "", starts_on: "", due_on: "", status: "active",
};

function toForm(goal: Goal): FormState {
  return {
    name: goal.name, goal_type: goal.goal_type, metric: goal.metric, metric_label: goal.metric_label ?? "",
    data_source: goal.data_source, unit: goal.unit, currency: goal.currency ?? "", direction: goal.direction,
    baseline_value: goal.baseline_value === null ? "" : String(Number(goal.baseline_value)),
    baseline_null_reason: goal.baseline_null_reason ?? "not_measured_yet",
    target_value: String(Number(goal.target_value)), starts_on: goal.starts_on, due_on: goal.due_on,
    status: goal.status,
  };
}

/** Request body: empty optional inputs become explicit nulls. */
function toBody(form: FormState): Record<string, unknown> {
  const hasBaseline = form.baseline_value.trim() !== "";
  return {
    name: form.name, goal_type: form.goal_type, metric: form.metric,
    metric_label: form.metric === "custom" ? form.metric_label.trim() || null : null,
    data_source: form.data_source, unit: form.unit,
    currency: form.unit === "currency" ? form.currency.trim().toUpperCase() || null : null,
    direction: form.direction,
    baseline_value: hasBaseline ? form.baseline_value.trim() : null,
    baseline_null_reason: hasBaseline ? null : form.baseline_null_reason,
    target_value: form.target_value.trim(), starts_on: form.starts_on, due_on: form.due_on,
    status: form.status,
  };
}

export function GoalsSection({
  orgId,
  brandId,
  canWrite,
  onChanged,
}: {
  orgId: string;
  brandId: string;
  canWrite: boolean;
  /** Called after a goal was created, changed or archived. */
  onChanged?: () => void;
}) {
  const { t, tCode, format } = useLocale();
  const base = `/orgs/${orgId}/brands/${brandId}/goals`;
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [editing, setEditing] = useState<Goal | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [rules, setRules] = useState<GoalRules | null>(null);
  const [rulesFailed, setRulesFailed] = useState(false);

  const load = useCallback(() => {
    api<{ items: Goal[] }>(base)
      .then((data) => {
        setGoals(data.items);
        setError(null);
      })
      .catch(setError);
  }, [base]);
  useEffect(load, [load]);
  // The rules say which units fit each metric. Until they are loaded the form
  // offers no unit and cannot be saved; the server validates in any case.
  const loadRules = useCallback(() => {
    setRulesFailed(false);
    api<GoalRules>("/goal-rules")
      .then((loaded) => {
        setRules(loaded);
        // A form filled in (or opened for editing) while the rules were pending.
        setForm((current) => reconcileUnitAndCurrency(loaded, current));
      })
      .catch(() => setRulesFailed(true));
  }, []);
  useEffect(loadRules, [loadRules]);

  // Every change goes through here: a unit that stops fitting the metric is
  // replaced, and the currency is dropped as soon as the unit is not money.
  const set = (name: string) => (event: { target: { value: string } }) =>
    setForm((current) => reconcileUnitAndCurrency(rules, { ...current, [name]: event.target.value }));

  function startEdit(goal: Goal | null) {
    setEditing(goal);
    setForm(goal ? reconcileUnitAndCurrency(rules, toForm(goal)) : EMPTY);
    setFormError(null);
  }

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setFormError(null);
    try {
      await action();
      startEdit(null);
      onChanged?.();
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
      load();
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSave) return;
    void run(() =>
      editing
        ? api<Goal>(`${base}/${editing.id}`, { method: "PATCH", body: { ...toBody(form), version: editing.version } })
        : api<Goal>(base, { method: "POST", body: toBody(form) }),
    );
  }

  const unitOptions = unitsFor(rules, form.metric);
  const canSave = unitAllowed(rules, form.metric, form.unit);

  const amount = (goal: Goal, value: string | null) => {
    if (value === null) return tCode("baselineReasons", goal.baseline_null_reason, "common.unknown");
    if (goal.unit === "currency" && goal.currency) return format.currency(value, goal.currency);
    return goal.unit === "percent" ? format.percent(Number(value)) : format.number(Number(value));
  };
  const select = (name: string, options: string[], section: string, disabled = false) => (
    <div className="field">
      <label htmlFor={`goal-${name}`}>{t(`fields.${name}`)}</label>
      <select id={`goal-${name}`} value={form[name]} onChange={set(name)} disabled={disabled}>
        {options.map((option) => (
          <option key={option} value={option}>
            {t(`${section}.${option}`)}
          </option>
        ))}
      </select>
    </div>
  );
  const input = (name: string, type: string, required = false, extra: Record<string, string> = {}, help?: string) => (
    <div className="field">
      <label htmlFor={`goal-${name}`}>{t(`fields.${name}`)}</label>
      <input id={`goal-${name}`} type={type} value={form[name]} onChange={set(name)} required={required}
             aria-describedby={help ? `goal-${name}-help` : undefined} {...extra} />
      {help && (
        <small id={`goal-${name}-help`} className="muted">
          {t(help)}
        </small>
      )}
    </div>
  );

  return (
    <section className="card" aria-labelledby="goals-title">
      <h2 id="goals-title">{t("goals.title")}</h2>
      <p className="muted">{t("goals.help")}</p>
      <ErrorMessage error={error} />
      {goals?.length === 0 && <p className="muted">{t("goals.empty")}</p>}
      {goals && goals.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("fields.name")}</th>
                <th scope="col">{t("fields.metric")}</th>
                <th scope="col">{t("fields.baseline_value")}</th>
                <th scope="col">{t("fields.target_value")}</th>
                <th scope="col">{t("goals.timeframe")}</th>
                <th scope="col">{t("fields.status")}</th>
                {canWrite && <th scope="col">{t("goals.actions")}</th>}
              </tr>
            </thead>
            <tbody>
              {goals.map((goal) => (
                <tr key={goal.id}>
                  <th scope="row">{goal.name}</th>
                  <td>
                    {goal.metric === "custom" ? goal.metric_label : t(`metrics.${goal.metric}`)}
                    <br />
                    <small className="muted">{t(`dataSources.${goal.data_source}`)}</small>
                  </td>
                  <td>{amount(goal, goal.baseline_value)}</td>
                  <td>{amount(goal, goal.target_value)}</td>
                  <td>
                    {format.date(goal.starts_on)} – {format.date(goal.due_on)}
                  </td>
                  <td>{t(`goalStatus.${goal.status}`)}</td>
                  {canWrite && (
                    <td>
                      <div className="row">
                        <button type="button" className="button-quiet" onClick={() => startEdit(goal)}
                                aria-label={t("goals.editNamed", { name: goal.name })}>
                          {t("goals.edit")}
                        </button>
                        <button type="button" className="button-quiet" disabled={busy}
                                aria-label={t("goals.archiveNamed", { name: goal.name })}
                                onClick={() => void run(() => api(`${base}/${goal.id}/archive`, {
                                  method: "POST", body: { version: goal.version } }))}>
                          {t("goals.archive")}
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canWrite && (
        <form onSubmit={onSubmit} aria-labelledby="goal-form-title">
          <h3 id="goal-form-title">{editing ? t("goals.editTitle", { name: editing.name }) : t("goals.new")}</h3>
          <ErrorMessage error={formError} />
          {!rules && !rulesFailed && (
            <p className="muted" role="status" id="goal-rules-status">
              {t("goals.rulesLoading")}
            </p>
          )}
          {!rules && rulesFailed && (
            <div className="alert" role="alert" id="goal-rules-status">
              <p>{t("goals.rulesFailed")}</p>
              <button type="button" className="button-quiet" onClick={loadRules}>
                {t("goals.rulesRetry")}
              </button>
            </div>
          )}
          <div className="form-grid">
            {input("name", "text", true)}
            {select("goal_type", GOAL_TYPES, "goalTypes")}
            {select("metric", METRICS, "metrics")}
            {form.metric === "custom" && input("metric_label", "text", true)}
            {select("data_source", DATA_SOURCES, "dataSources")}
            {select("unit", unitOptions.length > 0 ? unitOptions : [form.unit], "units", unitOptions.length === 0)}
            {form.unit === "currency" && input("currency", "text", true, { maxLength: "3", placeholder: "EUR" })}
            {select("direction", DIRECTIONS, "directions")}
            {input("baseline_value", "number", false, { min: "0", step: "any" }, "goals.baselineHelp")}
            {form.baseline_value.trim() === "" && select("baseline_null_reason", BASELINE_REASONS, "baselineReasons")}
            {input("target_value", "number", true, { min: "0", step: "any" }, "goals.targetHelp")}
            {input("starts_on", "date", true)}
            {input("due_on", "date", true)}
            {editing && select("status", EDIT_STATUSES, "goalStatus")}
          </div>
          <div className="row">
            <button type="submit" disabled={busy || !canSave}
                    aria-describedby={rules ? undefined : "goal-rules-status"}>
              {editing ? t("goals.save") : t("goals.create")}
            </button>
            {editing && (
              <button type="button" className="button-quiet" onClick={() => startEdit(null)}>
                {t("goals.cancelEdit")}
              </button>
            )}
          </div>
        </form>
      )}
    </section>
  );
}
