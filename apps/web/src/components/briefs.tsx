"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorMessage, StatusBadge } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { ApiError, type Goal, type Job, api, newIdempotencyKey } from "@/lib/api";

/** Request a synthetic brief for one of the brand's goals, and reopen earlier
 * ones. Offline only: the built-in fake provider fills a fixed template. */
export function BriefsSection({
  orgId,
  brandId,
  canSubmit,
  goalsVersion,
}: {
  orgId: string;
  brandId: string;
  canSubmit: boolean;
  /** Changes whenever the goals of the brand change, to reload the choices. */
  goalsVersion: number;
}) {
  const { t, format } = useLocale();
  const router = useRouter();
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [briefs, setBriefs] = useState<Job[] | null>(null);
  const [goalId, setGoalId] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // One key per intent: a double click creates a single job.
  const idempotencyKey = useRef(newIdempotencyKey());

  useEffect(() => {
    api<{ items: Goal[] }>(`/orgs/${orgId}/brands/${brandId}/goals`)
      .then((data) => {
        setGoals(data.items);
        setGoalId((current) => (data.items.some((goal) => goal.id === current) ? current : (data.items[0]?.id ?? "")));
      })
      .catch(() => setGoals([]));
  }, [orgId, brandId, goalsVersion]);

  const loadBriefs = useCallback(() => {
    api<{ items: Job[] }>(`/orgs/${orgId}/jobs?brand_id=${brandId}&kind=evidence_brief`)
      .then((data) => setBriefs(data.items))
      .catch(() => setBriefs([]));
  }, [orgId, brandId]);
  useEffect(loadBriefs, [loadBriefs]);

  async function onGenerate() {
    setBusy(true);
    setError(null);
    try {
      const job = await api<Job>(`/orgs/${orgId}/jobs`, {
        method: "POST",
        body: { kind: "evidence_brief", brand_id: brandId, goal_id: goalId },
        headers: { "idempotency-key": idempotencyKey.current },
      });
      idempotencyKey.current = newIdempotencyKey();
      router.push(`/jobs/${job.id}`);
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  const goalName = (job: Job) => {
    const goal = job.input.goal;
    return typeof goal === "object" && goal !== null && "name" in goal ? String(goal.name) : t("common.none");
  };
  const notEnabled = error instanceof ApiError && error.code === "provider_not_configured";

  return (
    <section className="card" aria-labelledby="briefs-title">
      <h2 id="briefs-title">{t("briefs.title")}</h2>
      <p className="notice" role="note">
        <strong>{t("briefs.syntheticTitle")}</strong> {t("briefs.sectionNotice")}
      </p>

      {canSubmit && goals?.length === 0 && <p className="muted">{t("briefs.needGoal")}</p>}
      {canSubmit && goals && goals.length > 0 && (
        <>
          <ErrorMessage error={error} />
          {notEnabled && <p className="muted">{t("briefs.notEnabled")}</p>}
          <div className="form-grid">
            <div className="field">
              <label htmlFor="brief-goal">{t("briefs.goalLabel")}</label>
              <select id="brief-goal" value={goalId} onChange={(event) => setGoalId(event.target.value)}>
                {goals.map((goal) => (
                  <option key={goal.id} value={goal.id}>
                    {goal.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="row">
            <button type="button" onClick={onGenerate} disabled={busy || !goalId}>
              {busy ? t("jobs.submitting") : t("briefs.generate")}
            </button>
          </div>
        </>
      )}

      <h3>{t("briefs.earlier")}</h3>
      {briefs?.length === 0 && <p className="muted">{t("briefs.empty")}</p>}
      {briefs && briefs.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("jobs.created")}</th>
                <th scope="col">{t("briefs.goalColumn")}</th>
                <th scope="col">{t("jobs.status")}</th>
                <th scope="col">{t("goals.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {briefs.map((job) => (
                <tr key={job.id}>
                  <th scope="row">{format.dateTime(job.created_at)}</th>
                  <td>{goalName(job)}</td>
                  <td>
                    <StatusBadge status={job.status} />
                  </td>
                  <td>
                    <Link href={`/jobs/${job.id}`} aria-label={t("briefs.openNamed", { name: goalName(job) })}>
                      {t("briefs.open")}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
