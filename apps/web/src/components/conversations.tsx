"use client";

import Link from "next/link";
import { useCallback, useRef, useState } from "react";
import { ErrorMessage, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { api } from "@/lib/api";
import {
  type ConversationEvent,
  type ConversationForm,
  type ConversationSubmitted,
  type SyntheticComment,
  DEFAULT_FORM,
  buildPayload,
  denialKey,
  isDuplicate,
  needsPolling,
  newEventIds,
  newestFirst,
  outcomeKey,
} from "@/lib/conversations";

/** Result label of one event, with the denial reason when a reply was denied. */
export function useOutcomeLabel() {
  const { t } = useLocale();
  return (event: Pick<ConversationEvent, "outcome" | "denial_reason">) =>
    t(outcomeKey(event.outcome), { reason: t(denialKey(event.denial_reason)) });
}

/** Simulate invented Instagram comments and read what the offline flow did.
 * Nothing is sent and no Instagram account is connected. */
export function ConversationsSection({
  orgId,
  brandId,
  canRead,
  canSimulate,
}: {
  orgId: string;
  brandId: string;
  canRead: boolean;
  canSimulate: boolean;
}) {
  const { t } = useLocale();
  const outcomeLabel = useOutcomeLabel();
  const [events, setEvents] = useState<ConversationEvent[] | null>(null);
  const [form, setForm] = useState<ConversationForm>(DEFAULT_FORM);
  const [error, setError] = useState<unknown>(null);
  const [status, setStatus] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [lastPayload, setLastPayload] = useState<SyntheticComment | null>(null);
  const base = `/orgs/${orgId}/brands/${brandId}/conversation-events`;

  const load = useCallback(() => {
    if (!canRead) return;
    api<{ items: ConversationEvent[] }>(base)
      .then((data) => setEvents(newestFirst(data.items)))
      .catch(() => setEvents((current) => current ?? []));
  }, [base, canRead]);
  // Refresh every 2 s only while an event is waiting for its job.
  usePolling(load, 2000, canRead && needsPolling(events));

  const submit = useCallback(
    async (payload: SyntheticComment) => {
      setBusy(true);
      setError(null);
      setStatus("");
      try {
        const response = await api<ConversationSubmitted>(`${base}/synthetic`, { method: "POST", body: payload });
        setLastPayload(payload);
        setStatus(isDuplicate(response) ? t("conversations.duplicate") : t("conversations.received"));
        load();
      } catch (caught) {
        setError(caught);
      } finally {
        setBusy(false);
      }
    },
    [base, load, t],
  );

  // A new submit gets fresh ids; the resend reuses the last payload as is.
  const idsRef = useRef(newEventIds);
  function onSimulate() {
    const payload = buildPayload(form, idsRef.current());
    if (!payload) {
      setError(null);
      setStatus(t("conversations.invalidForm"));
      return;
    }
    void submit(payload);
  }

  return (
    <section id="conversations" className="card" aria-labelledby="conversations-title">
      <h2 id="conversations-title">{t("conversations.title")}</h2>
      <p className="notice" role="note">
        <strong>{t("conversations.simulatedTitle")}</strong> {t("conversations.sectionNotice")}
      </p>

      {canSimulate && (
        <>
          <h3>{t("conversations.formTitle")}</h3>
          <ErrorMessage error={error} />
          <div className="form-grid">
            <div className="field">
              <label htmlFor="conversation-username">{t("conversations.username")}</label>
              <input
                id="conversation-username"
                value={form.username}
                onChange={(event) => setForm({ ...form, username: event.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="conversation-text">{t("conversations.text")}</label>
              <input
                id="conversation-text"
                value={form.text}
                onChange={(event) => setForm({ ...form, text: event.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="conversation-age">{t("conversations.ageHours")}</label>
              <input
                id="conversation-age"
                type="number"
                min={0}
                step="any"
                value={form.ageHours}
                onChange={(event) => setForm({ ...form, ageHours: event.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="conversation-messaging">
                <input
                  id="conversation-messaging"
                  type="checkbox"
                  checked={form.messagingEnabled}
                  onChange={(event) => setForm({ ...form, messagingEnabled: event.target.checked })}
                />{" "}
                {t("conversations.messagingAllowed")}
              </label>
            </div>
          </div>
          <div className="row">
            <button id="conversation-simulate" type="button" onClick={onSimulate} disabled={busy}>
              {busy ? t("conversations.sending") : t("conversations.simulate")}
            </button>
            <button
              id="conversation-resend"
              type="button"
              onClick={() => lastPayload && void submit(lastPayload)}
              disabled={busy || !lastPayload}
            >
              {t("conversations.resend")}
            </button>
          </div>
        </>
      )}
      <p id="conversation-status" role="status" aria-live="polite" className="muted">
        {status}
      </p>

      <h3>{t("conversations.earlier")}</h3>
      {!canRead && <p className="notice">{t("conversations.noPermission")}</p>}
      {canRead && events?.length === 0 && <p className="muted">{t("conversations.empty")}</p>}
      {canRead && events && events.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("conversations.username_col")}</th>
                <th scope="col">{t("conversations.comment_col")}</th>
                <th scope="col">{t("conversations.outcome_col")}</th>
                <th scope="col">{t("goals.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.id} data-testid="conversation-event">
                  <th scope="row">{event.author_username}</th>
                  <td>{event.body}</td>
                  <td data-testid="conversation-outcome">{outcomeLabel(event)}</td>
                  <td>
                    <Link
                      href={`/conversations/${event.id}`}
                      aria-label={t("conversations.openTraceNamed", { name: event.author_username })}
                    >
                      {t("conversations.openTrace")}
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
