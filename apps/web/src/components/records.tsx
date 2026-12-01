"use client";

import Link from "next/link";
import { useLocale } from "@/i18n/LocaleProvider";
import type { AuditEvent, UsageEvent } from "@/lib/api";

export function AuditTable({ events, linkJobs }: { events: AuditEvent[]; linkJobs?: boolean }) {
  const { t, tCode, format } = useLocale();
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{t("activity.when")}</th>
            <th scope="col">{t("activity.action")}</th>
            <th scope="col">{t("activity.actor")}</th>
            <th scope="col">{t("activity.details")}</th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr key={event.id}>
              <td>{format.dateTime(event.created_at)}</td>
              <td>{tCode("actions", event.action)}</td>
              {/* Actor labels and event data are stored facts, not UI text. */}
              <td>{event.actor_label}</td>
              <td>
                {linkJobs && event.job_id && (
                  <>
                    <Link href={`/jobs/${event.job_id}`}>{t("jobs.open")}</Link>{" "}
                  </>
                )}
                {Object.keys(event.data).length > 0 && <code>{JSON.stringify(event.data)}</code>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function UsageTable({ events, linkJobs }: { events: UsageEvent[]; linkJobs?: boolean }) {
  const { t, tCode, format } = useLocale();
  const unknown = (reason: string | null) =>
    t("usage.unknownBecause", { reason: tCode("reasons", reason, "common.unknown") });
  // Provider columns only where an AI provider was involved: the requested
  // and the reported model are shown separately and never merged.
  const withProvider = events.some((usage) => usage.provider !== null);

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{t("activity.when")}</th>
            <th scope="col">{t("jobs.attempt")}</th>
            <th scope="col">{t("usage.outcome")}</th>
            <th scope="col">{t("usage.duration")}</th>
            <th scope="col">{t("usage.cpu")}</th>
            <th scope="col">{t("usage.memory")}</th>
            {withProvider && (
              <>
                <th scope="col">{t("usage.provider")}</th>
                <th scope="col">{t("usage.requestedModel")}</th>
                <th scope="col">{t("usage.reportedModel")}</th>
              </>
            )}
            <th scope="col">{t("usage.tokens")}</th>
            <th scope="col">{t("usage.cost")}</th>
          </tr>
        </thead>
        <tbody>
          {events.map((usage) => (
            <tr key={usage.id}>
              <td>
                {linkJobs ? (
                  <Link href={`/jobs/${usage.job_id}`}>{format.dateTime(usage.created_at)}</Link>
                ) : (
                  format.dateTime(usage.created_at)
                )}
              </td>
              <td>{format.number(usage.attempt)}</td>
              <td>{tCode("outcomes", usage.outcome)}</td>
              <td>{usage.duration_ms === null ? t("usage.notMeasured") : format.duration(usage.duration_ms)}</td>
              <td>
                {usage.cpu_user_ms === null || usage.cpu_system_ms === null
                  ? unknown(usage.resources_null_reason)
                  : format.duration(usage.cpu_user_ms + usage.cpu_system_ms)}
              </td>
              <td>
                {usage.peak_memory_bytes === null
                  ? unknown(usage.resources_null_reason)
                  : format.bytes(usage.peak_memory_bytes)}
              </td>
              {withProvider && (
                <>
                  <td>{usage.provider ?? "–"}</td>
                  <td>{usage.requested_model ?? t("usage.notSpecified")}</td>
                  <td>{usage.model ?? t("usage.notReported")}</td>
                </>
              )}
              <td>
                {usage.input_tokens === null || usage.output_tokens === null
                  ? unknown(usage.tokens_null_reason)
                  : format.number(usage.input_tokens + usage.output_tokens)}
              </td>
              <td>
                {usage.cost_amount === null || usage.cost_currency === null
                  ? unknown(usage.cost_null_reason)
                  : format.currency(usage.cost_amount, usage.cost_currency)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
