"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Budget, type BudgetReservation, api } from "@/lib/api";
import { useSession } from "@/lib/session";

const CATEGORIES = ["ai_inference", "research", "media_processing", "other"];

export default function BudgetsPage() {
  const { t, tCode, format } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const canRead = can("budget:read");
  const canWrite = can("budget:write");
  const [budgets, setBudgets] = useState<Budget[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [reservations, setReservations] = useState<BudgetReservation[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!orgId || !canRead) return;
    api<{ items: Budget[] }>(`/orgs/${orgId}/budgets`)
      .then((data) => {
        setBudgets(data.items);
        setError(null);
      })
      .catch(setError);
  }, [orgId, canRead]);

  useEffect(() => {
    setBudgets(null);
    setSelected(null);
    load();
  }, [load]);

  useEffect(() => {
    setReservations(null);
    if (!orgId || !selected) return;
    api<{ items: BudgetReservation[] }>(`/orgs/${orgId}/budgets/${selected}/reservations`)
      .then((data) => setReservations(data.items))
      .catch(setError);
  }, [orgId, selected]);

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const provider = String(form.get("provider") ?? "").trim().toLowerCase();
    setBusy(true);
    setFormError(null);
    try {
      await api<Budget>(`/orgs/${orgId}/budgets`, {
        method: "POST",
        body: {
          category: String(form.get("category")),
          provider: provider || null,
          period_month: `${String(form.get("period_month"))}-01`,
          currency: String(form.get("currency") ?? "").trim().toUpperCase(),
          limit_amount: String(form.get("limit_amount") ?? "").trim(),
        },
      });
      formElement.reset();
      load();
    } catch (caught) {
      setFormError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  const money = (amount: string, currency: string) => format.currency(amount, currency);
  const current = budgets?.find((budget) => budget.id === selected);

  return (
    <>
      <div className="row spread">
        <h1>{t("budgets.title")}</h1>
        {canRead && (
          <button type="button" className="button-quiet" onClick={load}>
            {t("common.refresh")}
          </button>
        )}
      </div>
      <p className="muted">{t("budgets.help")}</p>
      <ErrorMessage error={error} />
      {!canRead && <p className="notice">{t("common.noPermission")}</p>}

      {canRead && (
        <section className="card" aria-label={t("budgets.title")}>
          {budgets === null && !error && <p className="muted">{t("app.loading")}</p>}
          {budgets?.length === 0 && <p className="muted">{t("budgets.empty")}</p>}
          {budgets && budgets.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t("budgets.scope")}</th>
                    <th scope="col">{t("budgets.period")}</th>
                    <th scope="col">{t("budgets.limit")}</th>
                    <th scope="col">{t("budgets.actual")}</th>
                    <th scope="col">{t("budgets.reserved")}</th>
                    <th scope="col">{t("budgets.unresolved")}</th>
                    <th scope="col">{t("budgets.available")}</th>
                  </tr>
                </thead>
                <tbody>
                  {budgets.map((budget) => (
                    <tr key={budget.id}>
                      <th scope="row">
                        <button type="button" className="button-quiet" onClick={() => setSelected(budget.id)}
                                aria-pressed={selected === budget.id}>
                          {t(`budgetCategories.${budget.category}`)}
                          {budget.provider ? ` · ${budget.provider}` : ""}
                        </button>
                        {budget.status === "closed" && <small className="muted"> {t("budgets.closed")}</small>}
                      </th>
                      <td>{format.month(budget.period_month)}</td>
                      <td>{money(budget.limit_amount, budget.currency)}</td>
                      <td>{money(budget.actual_settled, budget.currency)}</td>
                      <td>{money(budget.reserved_estimate, budget.currency)}</td>
                      <td>
                        {money(budget.unresolved_estimate, budget.currency)}
                        {budget.unresolved_count > 0 && (
                          <small className="muted"> {t("budgets.needsReview", { count: budget.unresolved_count })}</small>
                        )}
                      </td>
                      <td>
                        {money(budget.available, budget.currency)}
                        {budget.over_limit && <strong> {t("budgets.overLimit")}</strong>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted">
            <small>{t("budgets.legend")}</small>
          </p>
        </section>
      )}

      {canRead && current && (
        <section className="card" aria-labelledby="reservations-title">
          <h2 id="reservations-title">
            {t("budgets.reservationsFor", {
              name: `${t(`budgetCategories.${current.category}`)}${current.provider ? ` · ${current.provider}` : ""}`,
            })}
          </h2>
          {reservations?.length === 0 && <p className="muted">{t("budgets.noReservations")}</p>}
          {reservations && reservations.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t("activity.when")}</th>
                    <th scope="col">{t("fields.status")}</th>
                    <th scope="col">{t("budgets.estimate")}</th>
                    <th scope="col">{t("budgets.actualCharge")}</th>
                    <th scope="col">{t("budgets.providerIdentity")}</th>
                    <th scope="col">{t("activity.details")}</th>
                  </tr>
                </thead>
                <tbody>
                  {reservations.map((item) => (
                    <tr key={item.id}>
                      <td>{format.dateTime(item.created_at)}</td>
                      <td>{t(`reservationStatus.${item.status}`)}</td>
                      <td>{money(item.amount_reserved, item.currency)}</td>
                      <td>
                        {item.actual_amount === null
                          ? t(`budgets.noActual_${item.status}`)
                          : money(item.actual_amount, item.currency)}
                      </td>
                      <td>
                        <code>{item.provider_operation_id}</code>
                        <br />
                        <small>
                          {item.dispatched_at
                            ? t("budgets.sentAt", { date: format.dateTime(item.dispatched_at) })
                            : t("budgets.notSent")}
                        </small>
                        {item.provider_identity_scheme === "legacy_operation_key" && (
                          <small className="muted"> {t("budgets.legacyIdentity")}</small>
                        )}
                        {item.dispatched_at && item.request_fingerprint_version !== "v2" && (
                          <small className="muted"> {t("budgets.notVerifiable")}</small>
                        )}
                      </td>
                      <td>
                        {item.description}
                        {item.resolution_reason && <code> {tCode("reservationReasons", item.resolution_reason)}</code>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {canWrite && (
        <section className="card" aria-labelledby="new-budget-title">
          <h2 id="new-budget-title">{t("budgets.new")}</h2>
          <ErrorMessage error={formError} />
          <form onSubmit={onCreate}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="category">{t("fields.category")}</label>
                <select id="category" name="category">
                  {CATEGORIES.map((category) => (
                    <option key={category} value={category}>
                      {t(`budgetCategories.${category}`)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="provider">{t("fields.provider")}</label>
                <input id="provider" name="provider" aria-describedby="provider-help" />
                <small id="provider-help" className="muted">{t("budgets.providerHelp")}</small>
              </div>
              <div className="field">
                <label htmlFor="period_month">{t("fields.period_month")}</label>
                <input id="period_month" name="period_month" inputMode="numeric" pattern="\d{4}-(0[1-9]|1[0-2])"
                       placeholder="2026-12" required />
              </div>
              <div className="field">
                <label htmlFor="currency">{t("fields.currency")}</label>
                <input id="currency" name="currency" maxLength={3} placeholder="USD" required />
              </div>
              <div className="field">
                <label htmlFor="limit_amount">{t("fields.limit_amount")}</label>
                <input id="limit_amount" name="limit_amount" type="number" min="0" step="any" required />
              </div>
            </div>
            <button type="submit" disabled={busy}>
              {t("budgets.create")}
            </button>
          </form>
        </section>
      )}
    </>
  );
}
