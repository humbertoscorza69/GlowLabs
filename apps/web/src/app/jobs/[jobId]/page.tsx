"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import { BriefResult } from "@/components/brief-result";
import { AuditTable, UsageTable } from "@/components/records";
import { ErrorMessage, StatusBadge, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import {
  type AuditEvent,
  type Job,
  type JobResult,
  TERMINAL_STATUSES,
  type UsageEvent,
  api,
} from "@/lib/api";
import { asBrief, isSimulatedFailure } from "@/lib/brief";
import { useSession } from "@/lib/session";

export default function JobPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const { t, tCode, format } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const canSeeUsage = can("usage:read");

  const [job, setJob] = useState<Job | null>(null);
  const [result, setResult] = useState<JobResult | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [usage, setUsage] = useState<UsageEvent[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [cancelError, setCancelError] = useState<unknown>(null);
  const [cancelling, setCancelling] = useState(false);

  const finished = job ? TERMINAL_STATUSES.includes(job.status) : false;

  const load = useCallback(async () => {
    if (!orgId) return;
    const base = `/orgs/${orgId}/jobs/${jobId}`;
    try {
      const current = await api<Job>(base);
      setJob(current);
      setError(null);
      setEvents((await api<{ items: AuditEvent[] }>(`${base}/events`)).items);
      if (canSeeUsage) setUsage((await api<{ items: UsageEvent[] }>(`${base}/usage`)).items);
      if (current.status === "succeeded") setResult(await api<JobResult>(`${base}/result`));
    } catch (caught) {
      setError(caught);
    }
  }, [orgId, jobId, canSeeUsage]);
  // Poll while the job is active; one final load happens when it finishes.
  usePolling(() => void load(), 1000, Boolean(orgId) && !finished && !error);

  async function onCancel() {
    setCancelling(true);
    setCancelError(null);
    try {
      setJob(await api<Job>(`/orgs/${orgId}/jobs/${jobId}/cancel`, { method: "POST" }));
    } catch (caught) {
      setCancelError(caught);
    } finally {
      setCancelling(false);
    }
  }

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;

  const validation = result?.result.validation;
  const completeness = result?.result.completeness;
  const summary = result?.schema_version === "structured_summary.v1" ? result.result : null;
  const instagram = result?.schema_version === "instagram_sync.v1" ? result.result : null;
  const brief = asBrief(result?.schema_version, result?.result);
  // A failure the fake provider produced on purpose needs no action from anyone.
  const simulated = job ? isSimulatedFailure(job) : false;
  const errorCode = job?.error && typeof job.error.code === "string" ? job.error.code : null;

  return (
    <>
      {job && (
        <p>
          <Link href={`/brands/${job.brand_id}`}>← {t("common.back")}</Link>
        </p>
      )}
      <h1>{t("jobs.job")}</h1>
      <ErrorMessage error={error} />
      {!job && !error && <p className="muted">{t("app.loading")}</p>}

      {job && (
        <>
          <section className="card" aria-labelledby="status-title">
            <div className="row spread">
              <h2 id="status-title">{t(`kinds.${job.kind}`)}</h2>
              {/* Announce status changes to assistive technology. */}
              <span role="status" aria-live="polite">
                <StatusBadge status={job.status} />
              </span>
            </div>
            <label htmlFor="job-progress" className="muted">
              {t("jobs.progress")}: {format.percent(job.progress)}
              {job.progress_stage && !finished ? ` · ${tCode("stages", job.progress_stage)}` : ""}
            </label>
            <progress id="job-progress" max={100} value={job.progress} />
            <dl className="facts" style={{ marginTop: "1rem" }}>
              <dt>{t("jobs.attempt")}</dt>
              <dd>
                {t("jobs.attemptOf", {
                  attempt: format.number(job.attempt),
                  max: format.number(job.max_attempts),
                })}
              </dd>
              <dt>{t("jobs.created")}</dt>
              <dd>{format.dateTime(job.created_at)}</dd>
              <dt>{t("jobs.started")}</dt>
              <dd>{format.dateTime(job.started_at)}</dd>
              <dt>{t("jobs.finished")}</dt>
              <dd>{format.dateTime(job.finished_at)}</dd>
              {job.error && (
                <>
                  <dt>{t("jobs.error")}</dt>
                  <dd>
                    {simulated
                      ? tCode("simulatedErrors", errorCode, "errors.unknown")
                      : tCode("errors", errorCode, "errors.unknown")}
                  </dd>
                </>
              )}
            </dl>
            {simulated && (
              <p className="notice" role="note" style={{ marginTop: "1rem" }}>
                {t("jobs.simulatedNotice")}
              </p>
            )}
            {!finished && can("job:cancel") && (
              <div style={{ marginTop: "1rem" }}>
                <ErrorMessage error={cancelError} />
                <button
                  type="button"
                  className="button-danger"
                  onClick={onCancel}
                  disabled={cancelling || job.status === "cancel_requested"}
                >
                  {cancelling || job.status === "cancel_requested" ? t("jobs.cancelling") : t("jobs.cancel")}
                </button>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="result-title">
            <h2 id="result-title">{t("jobs.result")}</h2>
            {!result && !finished && <p className="muted">{t("jobs.resultPending")}</p>}
            {!result && finished && job.status !== "succeeded" && (
              <p className="muted">{t("jobs.resultNone")}</p>
            )}
            {result && brief && (
              <>
                <BriefResult brief={brief} />
                <details>
                  <summary>{t("jobs.rawJson")}</summary>
                  <pre className="json">{JSON.stringify(result.result, null, 2)}</pre>
                </details>
              </>
            )}
            {result && instagram && (
              <>
                {instagram.synthetic === true && <p className="notice">{t("instagram.summarySynthetic")}</p>}
                <dl className="facts">
                  <dt>{t("instagram.summarySource")}</dt>
                  <dd>
                    {instagram.source === "mock"
                      ? t("instagram.sourceMock")
                      : instagram.source === "live"
                        ? t("instagram.sourceLive")
                        : t("common.unknown")}
                  </dd>
                  <dt>{t("instagram.summaryMedia")}</dt>
                  <dd>{Array.isArray(instagram.media) ? format.number(instagram.media.length) : t("common.unknown")}</dd>
                  <dt>{t("instagram.summaryInsights")}</dt>
                  <dd>
                    {typeof instagram.insights_permission === "boolean"
                      ? t(instagram.insights_permission ? "common.yes" : "common.no")
                      : t("common.unknown")}
                  </dd>
                  <dt>{t("jobs.schemaVersion")}</dt>
                  <dd>
                    <code>{result.schema_version}</code>
                  </dd>
                  <dt>{t("jobs.resultHash")}</dt>
                  <dd>
                    <code>{result.result_hash}</code>
                  </dd>
                </dl>
              </>
            )}
            {result && summary && (
              <>
                {summary.synthetic === true && <p className="notice">{t("jobs.syntheticNotice")}</p>}
                <dl className="facts">
                  <dt>{t("jobs.summaryTitle")}</dt>
                  <dd>{summary.title}</dd>
                  <dt>{t("jobs.summaryPoints")}</dt>
                  <dd>
                    <ul>
                      {(summary.points ?? []).map((point) => (
                        <li key={point}>{point}</li>
                      ))}
                    </ul>
                  </dd>
                  <dt>{t("jobs.schemaVersion")}</dt>
                  <dd>
                    <code>{result.schema_version}</code>
                  </dd>
                  <dt>{t("jobs.resultHash")}</dt>
                  <dd>
                    <code>{result.result_hash}</code>
                  </dd>
                </dl>
                <details>
                  <summary>{t("jobs.rawJson")}</summary>
                  <pre className="json">{JSON.stringify(result.result, null, 2)}</pre>
                </details>
              </>
            )}
            {result && validation && completeness && (
              <>
                <dl className="facts">
                  <dt>{t("jobs.validationStatus")}</dt>
                  <dd>{tCode("validationStatus", validation.status)}</dd>
                  <dt>{t("jobs.completeness")}</dt>
                  <dd>{format.percent(completeness.percent)}</dd>
                  <dt>{t("jobs.schemaVersion")}</dt>
                  <dd>
                    <code>{result.schema_version}</code>
                  </dd>
                  <dt>{t("jobs.resultHash")}</dt>
                  <dd>
                    <code>{result.result_hash}</code>
                  </dd>
                </dl>
                {validation.issues.length > 0 && (
                  <>
                    <h3>{t("jobs.issues")}</h3>
                    <ul>
                      {validation.issues.map((issue) => (
                        <li key={`${issue.field}-${issue.code}`}>
                          <strong>{tCode("severity", issue.severity)}</strong> ·{" "}
                          {tCode("fields", issue.field)}: {tCode("issueCodes", issue.code)}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                <details>
                  <summary>{t("jobs.rawJson")}</summary>
                  <pre className="json">{JSON.stringify(result.result, null, 2)}</pre>
                </details>
              </>
            )}
          </section>

          <section className="card" aria-labelledby="timeline-title">
            <h2 id="timeline-title">{t("jobs.timeline")}</h2>
            <AuditTable events={events} />
          </section>

          <section className="card" aria-labelledby="usage-title">
            <h2 id="usage-title">{t("jobs.usage")}</h2>
            {!canSeeUsage && <p className="notice">{t("common.noPermission")}</p>}
            {canSeeUsage && usage.length === 0 && <p className="muted">{t("activity.usageEmpty")}</p>}
            {canSeeUsage && usage.length > 0 && <UsageTable events={usage} />}
          </section>
        </>
      )}
    </>
  );
}
