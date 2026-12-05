"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import { useOutcomeLabel } from "@/components/conversations";
import { AuditTable } from "@/components/records";
import { ErrorMessage, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { api } from "@/lib/api";
import { type ConversationTrace, denialKey, needsPolling } from "@/lib/conversations";
import { useSession } from "@/lib/session";

export default function ConversationTracePage() {
  const { eventId } = useParams<{ eventId: string }>();
  const { t, tCode, format } = useLocale();
  const { membership, loading, me, can } = useSession();
  const orgId = membership?.organization_id;
  const outcomeLabel = useOutcomeLabel();
  const [trace, setTrace] = useState<ConversationTrace | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    if (!orgId) return;
    api<ConversationTrace>(`/orgs/${orgId}/conversation-events/${eventId}`)
      .then((data) => {
        setTrace(data);
        setError(null);
      })
      .catch(setError);
  }, [orgId, eventId]);
  // Poll while the job has not set an outcome; one last load happens after.
  usePolling(load, 1000, Boolean(orgId) && !error && (trace === null || needsPolling([trace.event])));

  if (loading || !me) return <p className="muted">{t("app.loading")}</p>;
  if (!membership) return <p className="notice">{t("common.noOrganization")}</p>;
  if (!can("conversation:read")) return <p className="notice">{t("conversations.noPermission")}</p>;

  const event = trace?.event;
  const policy = trace?.policy ?? null;
  const allowed = policy?.allowed === true;
  const policyReason = typeof policy?.reason === "string" ? policy.reason : null;
  const policyVersion = typeof policy?.policy_version === "string" ? policy.policy_version : null;
  const lead = trace?.contacts[0];
  const handoff = trace?.handoffs[0];
  const reply = trace?.reply_intents[0];
  const step = (value: unknown) => tCode("conversationSteps", typeof value === "string" ? value : null, "common.unknown");

  return (
    <>
      {event && (
        <p>
          <Link href={`/brands/${event.brand_id}#conversations`}>← {t("common.back")}</Link>
        </p>
      )}
      <h1>{t("conversations.traceTitle")}</h1>
      <p className="notice" role="note" id="conversation-trace-notice">
        <strong>{t("conversations.simulatedTitle")}</strong> {t("conversations.traceNotice")}
      </p>
      <ErrorMessage error={error} />
      {!trace && !error && <p className="muted">{t("app.loading")}</p>}

      {trace && event && (
        <>
          <section className="card" aria-labelledby="trace-event-title">
            <h2 id="trace-event-title">{t("conversations.eventTitle")}</h2>
            <dl className="facts">
              <dt>{t("conversations.eventUsername")}</dt>
              <dd>{event.author_username}</dd>
              <dt>{t("conversations.eventText")}</dt>
              <dd>{event.body}</dd>
              <dt>{t("conversations.eventPost")}</dt>
              <dd><code>{event.post_id}</code></dd>
              <dt>{t("conversations.eventComment")}</dt>
              <dd><code>{event.comment_id}</code></dd>
              <dt>{t("conversations.eventId")}</dt>
              <dd><code>{event.external_event_id}</code></dd>
              <dt>{t("conversations.eventOutcome")}</dt>
              <dd id="trace-outcome" role="status" aria-live="polite">{outcomeLabel(event)}</dd>
            </dl>
          </section>

          <section className="card" aria-labelledby="trace-steps-title">
            <h2 id="trace-steps-title">{t("conversations.stepsTitle")}</h2>
            {trace.steps.length === 0 && <p className="muted">{t("conversations.stepsEmpty")}</p>}
            {trace.steps.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("conversations.stepNode")}</th>
                      <th scope="col">{t("conversations.stepType")}</th>
                      <th scope="col">{t("conversations.stepOutcome")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trace.steps.map((item, index) => (
                      <tr key={index} data-testid="conversation-step">
                        <th scope="row"><code>{String(item.node_id ?? "")}</code></th>
                        <td>{step(item.type)}</td>
                        <td>{step(item.outcome)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="trace-policy-title">
            <h2 id="trace-policy-title">{t("conversations.policyTitle")}</h2>
            {!policy && <p className="muted">{t("conversations.policyNone")}</p>}
            {policy && (
              <dl className="facts">
                <dt>{t("conversations.eventOutcome")}</dt>
                <dd data-testid="trace-policy-decision">
                  {allowed
                    ? t("conversations.policyAllowed")
                    : t("conversations.policyDenied", { reason: t(denialKey(policyReason)) })}
                </dd>
                {policyVersion && (
                  <>
                    <dt>{t("conversations.policyVersion")}</dt>
                    <dd><code>{policyVersion}</code></dd>
                  </>
                )}
              </dl>
            )}
            <p className="notice" role="note">{t("conversations.policyNotice")}</p>
          </section>

          <section className="card" aria-labelledby="trace-reply-title">
            <h2 id="trace-reply-title">{t("conversations.replyTitle")}</h2>
            {!reply && <p className="muted" data-testid="trace-reply-none">{t("conversations.replyNone")}</p>}
            {reply && (
              <dl className="facts" data-testid="trace-reply">
                <dt>{t("conversations.eventText")}</dt>
                <dd>{reply.body}</dd>
                <dt>{t("conversations.eventOutcome")}</dt>
                <dd>
                  <strong>{t("conversations.replyStatus")}</strong> ·{" "}
                  {t("conversations.replyTransport", { transport: reply.transport })}
                </dd>
              </dl>
            )}
          </section>

          <section className="card" aria-labelledby="trace-lead-title">
            <h2 id="trace-lead-title">{t("conversations.leadTitle")}</h2>
            {!lead && <p className="muted">{t("conversations.leadNone")}</p>}
            {lead && (
              <dl className="facts" data-testid="trace-lead">
                <dt>{t("conversations.eventUsername")}</dt>
                <dd>{lead.username}</dd>
                <dt>{t("conversations.leadStage")}</dt>
                <dd>{lead.stage}</dd>
                <dt>{t("conversations.leadEvents")}</dt>
                <dd>{format.number(lead.event_count)}</dd>
              </dl>
            )}
          </section>

          <section className="card" aria-labelledby="trace-handoff-title">
            <h2 id="trace-handoff-title">{t("conversations.handoffTitle")}</h2>
            {!handoff && <p className="muted">{t("conversations.handoffNone")}</p>}
            {handoff && (
              <dl className="facts" data-testid="trace-handoff">
                <dt>{t("conversations.handoffReason")}</dt>
                <dd><code>{handoff.reason}</code></dd>
                <dt>{t("conversations.handoffStatus")}</dt>
                <dd>{handoff.status === "open" ? t("conversations.handoffOpen") : handoff.status}</dd>
              </dl>
            )}
          </section>

          {event.job_id && (
            <section className="card" aria-labelledby="trace-job-title">
              <h2 id="trace-job-title">{t("conversations.jobTitle")}</h2>
              <Link href={`/jobs/${event.job_id}`}>{t("conversations.jobOpen")}</Link>
            </section>
          )}

          <section className="card" aria-labelledby="trace-timeline-title">
            <h2 id="trace-timeline-title">{t("conversations.timelineTitle")}</h2>
            {trace.audit_events.length === 0 && <p className="muted">{t("conversations.timelineEmpty")}</p>}
            {trace.audit_events.length > 0 && <AuditTable events={trace.audit_events} />}
          </section>
        </>
      )}
    </>
  );
}
