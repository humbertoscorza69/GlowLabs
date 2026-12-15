"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorMessage, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { api } from "@/lib/api";
import { METRIC_COLUMNS, errorKey } from "@/lib/instagram";
import {
  type HistoryView,
  type ImportOut,
  canResume,
  gapLines,
  importIsActive,
  importPercent,
  importStatusKey,
  needsReauthorization,
  parseMaxItems,
  pauseReasonKey,
  startBody,
  unavailableReasonKey,
  unavailableRows,
} from "@/lib/instagram-history";


type Started = { import: ImportOut; already_running: boolean };

/** History import of a brand: start, follow, cancel and resume it, and show how
 * much of the history is covered and what is missing. Unavailable is never 0. */
export function HistoryPanel({
  base,
  canSync,
  readOnly = false,
  refreshKey = 0,
  onFinished,
  onMessage,
}: {
  base: string;
  canSync: boolean;
  /** Only show what exists (the connection needs a new authorization, so nothing can be started). */
  readOnly?: boolean;
  /** Raised by the page after a decision on a replacement: read the history again. */
  refreshKey?: number;
  /** The import stopped moving: the connection and the stored posts may have changed. */
  onFinished: () => void;
  onMessage: (key: string, ok: boolean) => void;
}) {
  const { t, format } = useLocale();
  canSync = canSync && !readOnly;
  const [view, setView] = useState<HistoryView | null>(null);
  const [maxItems, setMaxItems] = useState("");
  const [maxInvalid, setMaxInvalid] = useState(false);
  const [busy, setBusy] = useState<"" | "start" | "cancel">("");
  const [error, setError] = useState<unknown>(null);
  const previousStatus = useRef<string | null>(null);

  const imported = view?.import ?? null;
  const active = importIsActive(imported?.status);

  const load = useCallback(async () => {
    try {
      const next = await api<HistoryView>(`${base}/history`);
      const before = previousStatus.current;
      previousStatus.current = next.import?.status ?? null;
      setView(next);
      if (before && importIsActive(before) && !importIsActive(next.import?.status)) onFinished();
    } catch (caught) {
      setError(caught);
    }
  }, [base, onFinished]);
  // One look on arrival, then every second while the import is moving.
  usePolling(() => void load(), 1000, active);
  useEffect(() => {
    if (refreshKey > 0) void load();
  }, [refreshKey, load]);

  async function start() {
    const parsed = parseMaxItems(maxItems);
    setMaxInvalid(!parsed.ok);
    if (!parsed.ok) return;
    setBusy("start");
    setError(null);
    try {
      const body = startBody(parsed.value);
      const started = await api<Started>(`${base}/history`, { method: "POST", body });
      previousStatus.current = started.import.status;
      setView((current) => ({ import: started.import, coverage: current?.coverage ?? emptyCoverage() }));
      setMaxItems("");
      onMessage(started.already_running ? "instagramHistory.alreadyRunning" : "instagramHistory.started", true);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy("");
    }
  }

  async function cancel() {
    setBusy("cancel");
    setError(null);
    try {
      const answer = await api<{ import: ImportOut }>(`${base}/history/cancel`, { method: "POST" });
      previousStatus.current = answer.import.status;
      setView((current) => ({ import: answer.import, coverage: current?.coverage ?? emptyCoverage() }));
      onMessage("instagramHistory.cancelled", true);
      await load();
    } catch (caught) {
      setError(caught);
      await load();
    } finally {
      setBusy("");
    }
  }

  const coverage = view?.coverage;
  const gaps = gapLines(coverage);
  const rows = unavailableRows(coverage);
  const resumable = canResume(imported);
  const percent = imported ? importPercent(imported) : null;
  const statusKey = importStatusKey(imported?.status);
  const pauseKey = pauseReasonKey(imported?.pause_reason);
  const metricLabel = (metric: string) => {
    const column = METRIC_COLUMNS.find((entry) => entry.metric === metric);
    return column ? t(`instagram.${column.id}`) : metric;
  };
  const date = (value: string | null | undefined) => (value ? format.dateTime(value) : t("common.none"));

  if (readOnly && view && !view.import) return null;

  return (
    <div data-testid="history-panel">
      <h3>{t("instagramHistory.title")}</h3>
      <ErrorMessage error={error} />
      {canSync && !active && !resumable && (
        <div className="field">
          <label htmlFor="instagram-history-max">{t("instagramHistory.maxItems")}</label>
          <input
            id="instagram-history-max"
            data-testid="history-max-items"
            type="text"
            inputMode="numeric"
            value={maxItems}
            onChange={(event) => setMaxItems(event.target.value)}
            aria-describedby="instagram-history-max-help"
            aria-invalid={maxInvalid}
          />
          <small id="instagram-history-max-help" className={maxInvalid ? "alert" : "muted"}>
            {maxInvalid ? t("instagramHistory.maxItemsInvalid") : t("instagramHistory.maxItemsHelp")}
          </small>
        </div>
      )}
      <div className="row">
        {canSync && !active && !resumable && (
          <button id="instagram-import-history" data-testid="history-import" type="button" onClick={() => void start()} disabled={busy !== ""}>
            {busy === "start" ? t("instagramHistory.importing") : t("instagramHistory.import")}
          </button>
        )}
        {canSync && resumable && (
          <button id="instagram-history-resume" data-testid="history-resume" type="button" onClick={() => void start()} disabled={busy !== ""}>
            {busy === "start" ? t("instagramHistory.resuming") : t("instagramHistory.resume")}
          </button>
        )}
        {canSync && active && (
          <button id="instagram-history-cancel" data-testid="history-cancel" type="button" onClick={() => void cancel()} disabled={busy !== ""}>
            {busy === "cancel" ? t("instagramHistory.cancelling") : t("instagramHistory.cancel")}
          </button>
        )}
      </div>

      {view && !imported && (
        <p className="muted" data-testid="history-never">
          {t("instagramHistory.neverImported")}
        </p>
      )}

      {imported && (
        <div data-testid="history-progress-panel" aria-live="polite">
          <p data-testid="history-status" data-status={imported.status} data-pause-reason={imported.pause_reason ?? ""}>
            <strong>{t("instagramHistory.status")}:</strong> {statusKey ? t(statusKey) : imported.status}
            {imported.status === "paused" && imported.pause_reason && (
              <span data-testid="history-pause-reason">
                {" "}
                {pauseKey ? t(pauseKey) : imported.pause_reason}
              </span>
            )}
          </p>
          {imported.error_code && (
            <p className="alert" role="note" data-testid="history-error">
              <strong>{t("instagramHistory.error")}:</strong> {errorKey(imported.error_code) ? t(errorKey(imported.error_code) ?? "") : imported.error_code}
            </p>
          )}
          {needsReauthorization(imported) && (
            <p className="notice" role="note" data-testid="history-reauthorize">
              {t("instagramHistory.reauthorize")}
            </p>
          )}
          <p>
            <progress
              data-testid="history-progress"
              aria-label={t("instagramHistory.progressLabel")}
              max={100}
              value={percent ?? (active ? undefined : 0)}
            />{" "}
            <span data-testid="history-percent">{percent === null ? t("common.none") : format.percent(percent)}</span>
          </p>
          {percent === null && <p className="muted">{t("instagramHistory.progressUnknown")}</p>}
          <dl className="facts">
            <dt>{t("instagramHistory.pages")}</dt>
            <dd data-testid="history-pages">{format.number(imported.pages_done)}</dd>
            <dt>{t("instagramHistory.stored")}</dt>
            <dd data-testid="history-stored">{format.number(coverage?.stored_total ?? imported.items_seen)}</dd>
            <dt>{t("instagramHistory.newItems")}</dt>
            <dd data-testid="history-new">{format.number(imported.items_new)}</dd>
            <dt>{t("instagramHistory.updated")}</dt>
            <dd data-testid="history-updated">{format.number(imported.items_updated)}</dd>
            <dt>{t("instagramHistory.skipped")}</dt>
            <dd data-testid="history-skipped">{format.number(imported.items_skipped)}</dd>
            <dt>{t("instagramHistory.providerCount")}</dt>
            <dd data-testid="history-provider-count">
              {imported.provider_media_count === null ? t("instagram.unavailableValue") : format.number(imported.provider_media_count)}
            </dd>
            <dt>{t("instagramHistory.oldest")}</dt>
            <dd data-testid="history-oldest">{date(coverage?.oldest_posted_at ?? imported.oldest_posted_at)}</dd>
          </dl>
        </div>
      )}

      {coverage && (
        <>
          <h4>{t("instagramHistory.gapsTitle")}</h4>
          {gaps.length === 0 ? (
            <p className="muted" data-testid="history-no-gaps">
              {t("instagramHistory.noGaps")}
            </p>
          ) : (
            <ul data-testid="history-gaps">
              {gaps.map((gap) => (
                <li key={gap.code} data-testid="history-gap" data-code={gap.code}>
                  {gap.key ? t(gap.key, { count: gap.count === null ? t("common.none") : format.number(gap.count) }) : gap.code}
                </li>
              ))}
            </ul>
          )}
          <h4>{t("instagramHistory.unavailableTitle")}</h4>
          {rows.length === 0 ? (
            <p className="muted">{t("instagramHistory.unavailableNone")}</p>
          ) : (
            <div className="table-wrap">
              <table data-testid="history-unavailable">
                <thead>
                  <tr>
                    <th scope="col">{t("instagramHistory.colMetric")}</th>
                    <th scope="col">{t("instagramHistory.colReason")}</th>
                    <th scope="col">{t("instagramHistory.colCount")}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => {
                    const key = unavailableReasonKey(row.reason);
                    return (
                      <tr key={`${row.metric}|${row.reason}`} data-testid="history-unavailable-row" data-metric={row.metric} data-reason={row.reason}>
                        <th scope="row">{metricLabel(row.metric)}</th>
                        <td>{key ? t(key) : row.reason}</td>
                        <td>{format.number(row.count)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function emptyCoverage(): HistoryView["coverage"] {
  return {
    stored_total: 0, oldest_posted_at: null, newest_posted_at: null, provider_media_count: null,
    by_product_type: {}, unavailable: [], gaps: [],
  };
}
