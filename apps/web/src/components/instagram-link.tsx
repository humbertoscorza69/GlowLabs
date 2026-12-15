"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorMessage, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { api } from "@/lib/api";
import {
  EXPIRY_CHOICES_HOURS,
  type LinkCreated,
  type LinkItem,
  expiryHours,
  linkCanRevoke,
  linkOutcomeKey,
  linkStatusKey,
} from "@/lib/instagram-history";

/** Client connection links of a brand: the agency generates a link, sends it to
 * the owner of the Instagram account, and sees here what happened with it.
 * The link is shown once; only its digest is stored. */
export function ClientLinks({
  base,
  canConnect,
  refreshKey = 0,
  onLinkUsed,
}: {
  base: string;
  canConnect: boolean;
  /** Raised by the page after a decision on a replacement: read the list again. */
  refreshKey?: number;
  /** A pending link was used (or finished its attempt): the connection may have changed. */
  onLinkUsed: () => void;
}) {
  const { t, format } = useLocale();
  const [items, setItems] = useState<LinkItem[] | null>(null);
  const [created, setCreated] = useState<LinkCreated | null>(null);
  const [hours, setHours] = useState<number>(72);
  const [busy, setBusy] = useState<"" | "create" | "revoke">("");
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [copy, setCopy] = useState<"" | "done" | "failed">("");
  const lastSeen = useRef<Map<string, string>>(new Map());

  const load = useCallback(async () => {
    try {
      const data = await api<{ items: LinkItem[] }>(`${base}/invitations`);
      // A link that changed since the last look (used, or a new attempt result) may have changed the connection.
      let changed = false;
      for (const item of data.items) {
        const signature = `${item.status}|${item.last_outcome_at ?? ""}`;
        const previous = lastSeen.current.get(item.id);
        if (previous !== undefined && previous !== signature && item.last_outcome_at) changed = true;
        lastSeen.current.set(item.id, signature);
      }
      setItems(data.items);
      if (changed) onLinkUsed();
    } catch (caught) {
      setError(caught);
    }
  }, [base, onLinkUsed]);

  // While a link is waiting for the client, look every 3 seconds.
  const waiting = items?.some((item) => item.status === "pending") ?? false;
  usePolling(() => void load(), 3000, waiting);
  useEffect(() => {
    if (refreshKey > 0) void load();
  }, [refreshKey, load]);
  useEffect(() => {
    setCopy("");
  }, [created]);

  async function onCreate() {
    setBusy("create");
    setError(null);
    setNotice(null);
    try {
      const link = await api<LinkCreated>(`${base}/invitations`, {
        method: "POST",
        body: { expires_in_hours: hours },
      });
      setCreated(link);
      setNotice("instagramLink.created");
      await load();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy("");
    }
  }

  async function onRevoke(id: string) {
    setBusy("revoke");
    setError(null);
    setNotice(null);
    try {
      await api(`${base}/invitations/${id}/revoke`, { method: "POST" });
      if (created?.id === id) setCreated(null);
      setNotice("instagramLink.revoked");
      await load();
    } catch (caught) {
      setError(caught);
      await load();
    } finally {
      setBusy("");
    }
  }

  async function onCopy() {
    if (!created) return;
    try {
      await navigator.clipboard.writeText(created.url);
      setCopy("done");
    } catch {
      setCopy("failed");
    }
  }

  return (
    <div data-testid="client-links">
      <h3>{t("instagramLink.listTitle")}</h3>
      {canConnect && (
        <>
          <p className="muted">{t("instagramLink.help")}</p>
          <div className="row">
            <label htmlFor="instagram-link-expiry">{t("instagramLink.expiryLabel")}</label>
            <select
              id="instagram-link-expiry"
              data-testid="client-link-expiry"
              value={hours}
              onChange={(event) => setHours(expiryHours(event.target.value))}
              disabled={busy !== ""}
            >
              {EXPIRY_CHOICES_HOURS.map((value) => (
                <option key={value} value={value}>
                  {t(`instagramLink.expiry${value}`)}
                </option>
              ))}
            </select>
            <button id="instagram-generate-link" data-testid="client-link-generate" type="button" onClick={() => void onCreate()} disabled={busy !== ""}>
              {busy === "create" ? t("instagramLink.generating") : t("instagramLink.generate")}
            </button>
          </div>
        </>
      )}
      <p role="status" aria-live="polite" className="muted" data-testid="client-link-notice">
        {notice ? t(notice) : ""}
      </p>
      <ErrorMessage error={error} />

      {created && (
        <div className="notice" data-testid="client-link-created">
          <p>
            <strong>{t("instagramLink.createdTitle")}</strong> · {t("instagramLink.expiresOn", { date: format.dateTime(created.expires_at) })}
          </p>
          <div className="row">
            <label htmlFor="instagram-link-url">{t("instagramLink.urlLabel")}</label>
            <input id="instagram-link-url" data-testid="client-link-url" type="text" readOnly value={created.url} size={60} onFocus={(event) => event.currentTarget.select()} />
            <button id="instagram-link-copy" data-testid="client-link-copy" type="button" onClick={() => void onCopy()}>
              {copy === "done" ? t("instagramLink.copied") : t("instagramLink.copy")}
            </button>
          </div>
          <p className="muted">{copy === "failed" ? t("instagramLink.copyFailed") : t("instagramLink.createdNote")}</p>
        </div>
      )}

      {items && items.length === 0 && (
        <p className="muted" data-testid="client-link-empty">
          {t("instagramLink.listEmpty")}
        </p>
      )}
      {items && items.length > 0 && (
        <div className="table-wrap">
          <table data-testid="client-link-list">
            <thead>
              <tr>
                <th scope="col">{t("instagramLink.colCreated")}</th>
                <th scope="col">{t("instagramLink.colExpires")}</th>
                <th scope="col">{t("instagramLink.colStatus")}</th>
                <th scope="col">{t("instagramLink.colOutcome")}</th>
                {canConnect && <th scope="col">{t("instagramLink.colActions")}</th>}
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const statusKey = linkStatusKey(item.status);
                const outcomeKey = linkOutcomeKey(item.last_outcome);
                return (
                  <tr key={item.id} data-testid="client-link-row" data-id={item.id} data-status={item.status}>
                    <th scope="row">{format.dateTime(item.created_at)}</th>
                    <td>{format.dateTime(item.expires_at)}</td>
                    <td data-testid="client-link-status">{statusKey ? t(statusKey) : item.status}</td>
                    <td data-testid="client-link-outcome" data-outcome={item.last_outcome ?? ""}>
                      {item.last_outcome ? (outcomeKey ? t(outcomeKey) : item.last_outcome) : t("common.none")}
                    </td>
                    {canConnect && (
                      <td>
                        {linkCanRevoke(item) && (
                          <button type="button" data-testid="client-link-revoke" className="button-danger" onClick={() => void onRevoke(item.id)} disabled={busy !== ""}>
                            {busy === "revoke" ? t("instagramLink.revoking") : t("instagramLink.revoke")}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
