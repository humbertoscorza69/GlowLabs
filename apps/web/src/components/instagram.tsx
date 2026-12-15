"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { InstagramMediaTable, InstagramProfile } from "@/components/instagram-data";
import { HistoryPanel } from "@/components/instagram-history";
import { ClientLinks } from "@/components/instagram-link";
import { ReplacementPanel } from "@/components/instagram-replacement";
import { ErrorMessage, usePolling } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { type Job, api } from "@/lib/api";
import {
  type InstagramConnection,
  type InstagramMedia,
  authorizationTarget,
  canStartConnect,
  errorKey,
  expiryLabel,
  outcomeKey,
  syncIsActive,
} from "@/lib/instagram";
import { MEDIA_PAGE, hasMoreMedia } from "@/lib/instagram-history";
import { showReplacement } from "@/lib/instagram-replacement";

type Authorization = { authorization_url: string };
type Submitted = { job_id: string; status: string; already_running: boolean };
type Message = { key: string; ok: boolean };
type MediaPage = { items: InstagramMedia[]; total: number };

/** Read-only Instagram connection of a brand: connect, choose the account,
 * read the profile and recent posts, disconnect. GlowLabs never publishes,
 * replies or sends messages. */
export function InstagramSection({
  orgId,
  brandId,
  canRead,
  canSync,
  canConnect,
}: {
  orgId: string;
  brandId: string;
  canRead: boolean;
  canSync: boolean;
  canConnect: boolean;
}) {
  const { t, format } = useLocale();
  const router = useRouter();
  const base = `/orgs/${orgId}/brands/${brandId}/instagram`;
  const [connection, setConnection] = useState<InstagramConnection | null>(null);
  const [media, setMedia] = useState<InstagramMedia[]>([]);
  const [mediaTotal, setMediaTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"" | "connect" | "select" | "sync" | "disconnect" | "approve" | "reject">("");
  const [confirming, setConfirming] = useState(false);
  const [choice, setChoice] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  // Raised after a decision on a replacement: the links list and the history look again.
  const [refreshKey, setRefreshKey] = useState(0);
  const checkedLastJob = useRef(false);
  const lastStatus = useRef<string | null>(null);

  /** Read the connection and, when something was read, the posts. */
  const reload = useCallback(async (): Promise<InstagramConnection | null> => {
    if (!canRead) return null;
    try {
      const current = await api<InstagramConnection>(base);
      lastStatus.current = current.status;
      setConnection(current);
      setChoice((previous) =>
        current.candidates.some((candidate) => candidate.id === previous) ? previous : (current.candidates[0]?.id ?? ""),
      );
      if (current.status === "connected") {
        const page = await api<MediaPage>(`${base}/media?limit=${MEDIA_PAGE}&offset=0`);
        setMedia(page.items);
        setMediaTotal(page.total);
      } else {
        setMedia([]);
        setMediaTotal(0);
      }
      return current;
    } catch (caught) {
      setError(caught);
      return null;
    }
  }, [base, canRead]);

  // On arrival: load, then show the outcome the server put in the address once.
  useEffect(() => {
    void reload().then(async (current) => {
      if (!current?.last_sync_job_id || checkedLastJob.current) return;
      checkedLastJob.current = true;
      // A read started before this page was opened may still be running.
      const job = await api<Job>(`/orgs/${orgId}/jobs/${current.last_sync_job_id}`).catch(() => null);
      if (job && syncIsActive(job.status)) setJobId(job.id);
    });
  }, [reload, orgId]);
  useEffect(() => {
    const key = outcomeKey(new URLSearchParams(window.location.search).get("instagram"));
    if (!key) return;
    const raw = new URLSearchParams(window.location.search).get("instagram");
    setMessage({ key, ok: raw === "connected" || raw === "choose_account" });
    router.replace(`/brands/${brandId}`, { scroll: false });
  }, [brandId, router]);

  // While a read is queued or running, ask for its job every second.
  const pollJob = useCallback(async () => {
    if (!jobId) return;
    const job = await api<Job>(`/orgs/${orgId}/jobs/${jobId}`).catch(() => null);
    if (!job || syncIsActive(job.status)) return;
    setJobId(null);
    const current = await reload();
    if (current?.status === "reauthorization_required") setMessage({ key: "instagram.reauthStatus", ok: false });
    else if (job.status === "succeeded") setMessage({ key: "instagram.syncDone", ok: true });
    else setMessage({ key: "instagram.syncFailed", ok: false });
  }, [jobId, orgId, reload]);
  usePolling(() => void pollJob(), 1000, jobId !== null);

  // A client link finished an attempt, or an import stopped: read the connection and the posts again.
  const onExternalChange = useCallback(async () => {
    const before = lastStatus.current;
    const current = await reload();
    if (!current || current.status === before) return;
    if (current.status === "reauthorization_required") setMessage({ key: "instagram.reauthStatus", ok: false });
    else if (current.status === "connected") setMessage({ key: "instagramOutcomes.connected", ok: true });
    else if (current.status === "needs_account_choice") setMessage({ key: "instagramOutcomes.choose_account", ok: true });
  }, [reload]);
  const onHistoryFinished = useCallback(async () => {
    const current = await reload();
    if (current?.status === "reauthorization_required") setMessage({ key: "instagram.reauthStatus", ok: false });
  }, [reload]);
  const onHistoryMessage = useCallback((key: string, ok: boolean) => setMessage({ key, ok }), []);

  async function onShowMore() {
    setLoadingMore(true);
    setError(null);
    try {
      const page = await api<MediaPage>(`${base}/media?limit=${MEDIA_PAGE}&offset=${media.length}`);
      setMedia((previous) => {
        const known = new Set(previous.map((item) => item.id));
        return [...previous, ...page.items.filter((item) => !known.has(item.id))];
      });
      setMediaTotal(page.total);
    } catch (caught) {
      setError(caught);
    } finally {
      setLoadingMore(false);
    }
  }

  async function run(kind: typeof busy, action: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy("");
    }
  }

  const onConnect = () =>
    run("connect", async () => {
      const authorization = await api<Authorization>(`${base}/connect`, { method: "POST" });
      const target = authorizationTarget(authorization.authorization_url);
      if (!target) throw new Error("unsafe authorization address");
      setMessage(null);
      window.location.assign(target);
    });

  const onSelect = () =>
    run("select", async () => {
      await api(`${base}/select-account`, { method: "POST", body: { ig_user_id: choice } });
      const current = await reload();
      setMessage({ key: current?.status === "connected" ? "instagramOutcomes.connected" : "instagramOutcomes.failed", ok: true });
    });

  const onSync = () =>
    run("sync", async () => {
      const submitted = await api<Submitted>(`${base}/sync`, { method: "POST" });
      setJobId(submitted.job_id);
      setMessage({ key: submitted.already_running ? "instagram.syncAlreadyRunning" : "instagram.syncRunning", ok: true });
    });

  const onDisconnect = () =>
    run("disconnect", async () => {
      await api(`${base}/disconnect`, { method: "POST" });
      setConfirming(false);
      setJobId(null);
      await reload();
      setMessage({ key: "instagram.disconnectedStatus", ok: true });
    });

  // Approve or reject a client's replacement. Either way (also when refused) the connection,
  // the links and the history are read again: the replacement may be gone or the connection changed.
  const onDecide = (kind: "approve" | "reject", id: string) =>
    run(kind, async () => {
      try {
        await api(`${base}/pending-replacement/${id}/${kind}`, { method: "POST" });
        setMessage({ key: kind === "approve" ? "instagramReplacement.approvedStatus" : "instagramReplacement.rejectedStatus", ok: true });
      } finally {
        await reload();
        setRefreshKey((value) => value + 1);
      }
    });

  const status = connection?.status;
  const syncing = jobId !== null;
  const expiry = connection ? expiryLabel(connection) : null;
  const lastError = connection?.last_error ?? null;
  const lastErrorNote = lastError && (
    <p className="alert" role="note" data-testid="instagram-last-error">
      <strong>{t("instagram.lastError")}:</strong> {errorKey(lastError) ? t(errorKey(lastError) ?? "") : lastError}
    </p>
  );
  const connectButton = (
    <>
      {canConnect ? (
        <button id="instagram-connect" type="button" onClick={() => void onConnect()} disabled={busy !== ""}>
          {busy === "connect" ? t("instagram.connecting") : t("instagram.connect")}
        </button>
      ) : (
        <p className="muted">{t("instagram.askAdmin")}</p>
      )}
    </>
  );

  return (
    <section id="instagram" className="card" aria-labelledby="instagram-title">
      <h2 id="instagram-title">{t("instagram.title")}</h2>
      <p className="notice" role="note">
        {t("instagram.readOnlyNote")}
      </p>
      {connection?.mode === "mock" && (
        <p id="instagram-mock-notice" className="notice" role="note">
          {t("instagram.mockNotice")}
        </p>
      )}
      <p
        id="instagram-status"
        role="status"
        aria-live="polite"
        className={message?.ok === false ? "notice" : "muted"}
      >
        {message ? t(message.key) : ""}
      </p>
      <ErrorMessage error={error} />

      {connection && canRead && showReplacement(connection.pending_replacement, canConnect) && (
        <ReplacementPanel
          replacement={connection.pending_replacement}
          busy={busy}
          onApprove={(id) => void onDecide("approve", id)}
          onReject={(id) => void onDecide("reject", id)}
        />
      )}

      {!canRead && <p className="notice">{t("instagram.noPermission")}</p>}
      {canRead && !connection && !error && <p className="muted">{t("instagram.loading")}</p>}

      {connection && connection.mode === null && <p className="muted">{t("instagram.notConfigured")}</p>}

      {connection && connection.mode !== null && status && canStartConnect(status) && (
        <>
          <p>{status === "reauthorization_required" ? t("instagram.reauthExplain") : t(status === "disconnected" ? "instagram.disconnectedInfo" : "instagram.notConnected")}</p>
          {connectButton}
        </>
      )}

      {connection && status === "needs_account_choice" && (
        <>
          <h3>{t("instagram.chooseTitle")}</h3>
          <p className="muted">{t("instagram.chooseHelp")}</p>
          <fieldset id="instagram-account-choice">
            <legend>{t("instagram.chooseLegend")}</legend>
            {connection.candidates.map((candidate) => (
              <div key={candidate.id}>
                <label htmlFor={`instagram-account-${candidate.id}`}>
                  <input
                    id={`instagram-account-${candidate.id}`}
                    type="radio"
                    name="instagram-account"
                    value={candidate.id}
                    checked={choice === candidate.id}
                    onChange={() => setChoice(candidate.id)}
                  />{" "}
                  @{candidate.username}
                </label>
              </div>
            ))}
          </fieldset>
          {canConnect ? (
            <button id="instagram-select-account" type="button" onClick={() => void onSelect()} disabled={busy !== "" || !choice}>
              {busy === "select" ? t("instagram.selecting") : t("instagram.selectAccount")}
            </button>
          ) : (
            <p className="muted">{t("instagram.askAdmin")}</p>
          )}
        </>
      )}

      {connection && status === "connected" && expiry && (
        <>
          <dl className="facts">
            <dt>{t("instagram.account")}</dt>
            <dd data-testid="instagram-username">@{connection.username}</dd>
            <dt>{t("instagram.connectedAt")}</dt>
            <dd>{format.dateTime(connection.connected_at)}</dd>
            <dt>{t("instagram.authorizationExpiry")}</dt>
            <dd data-testid="instagram-expiry">
              {expiry.date ? t(expiry.key, { date: format.dateTime(expiry.date) }) : t(expiry.key)}
            </dd>
            <dt>{t("instagram.permissions")}</dt>
            <dd>
              {t("instagram.permissionsBasic")}
              <br />
              <span data-testid="instagram-insights">
                {connection.insights_permission ? t("instagram.insightsYes") : t("instagram.insightsNo")}
              </span>
            </dd>
            <dt>{t("instagram.lastSynced")}</dt>
            <dd>
              {connection.last_synced_at ? format.dateTime(connection.last_synced_at) : t("instagram.neverSynced")}
              {connection.last_sync_job_id && (
                <>
                  {" · "}
                  <Link href={`/jobs/${connection.last_sync_job_id}`}>{t("instagram.openJob")}</Link>
                </>
              )}
            </dd>
          </dl>
          {lastErrorNote}
          <div className="row">
            {canSync && (
              <button id="instagram-sync" type="button" onClick={() => void onSync()} disabled={busy !== "" || syncing}>
                {busy === "sync" || syncing ? t("instagram.syncing") : t("instagram.sync")}
              </button>
            )}
            {canConnect && !confirming && (
              <button id="instagram-disconnect" type="button" className="button-danger" onClick={() => setConfirming(true)} disabled={busy !== ""}>
                {t("instagram.disconnect")}
              </button>
            )}
          </div>
          {confirming && (
            <div id="instagram-disconnect-confirm-box" className="notice" role="alertdialog" aria-labelledby="instagram-disconnect-title">
              <p id="instagram-disconnect-title">
                <strong>{t("instagram.disconnectWarningTitle")}</strong>
              </p>
              <p>{t("instagram.disconnectWarning")}</p>
              <div className="row">
                <button id="instagram-disconnect-confirm" type="button" className="button-danger" onClick={() => void onDisconnect()} disabled={busy !== ""}>
                  {busy === "disconnect" ? t("instagram.disconnecting") : t("instagram.disconnectConfirm")}
                </button>
                <button id="instagram-disconnect-cancel" type="button" onClick={() => setConfirming(false)} disabled={busy !== ""}>
                  {t("instagram.cancel")}
                </button>
              </div>
            </div>
          )}

          <HistoryPanel base={base} canSync={canSync} refreshKey={refreshKey} onFinished={() => void onHistoryFinished()} onMessage={onHistoryMessage} />
          {connection.profile && <InstagramProfile profile={connection.profile} />}
          {(connection.last_synced_at || mediaTotal > 0) && (
            <>
              <h3>{t("instagram.mediaTitle")}</h3>
              {media.length === 0 && <p className="muted">{t("instagram.mediaEmpty")}</p>}
              {media.length > 0 && <InstagramMediaTable items={media} />}
              {media.length > 0 && (
                <p className="muted" data-testid="instagram-media-count">
                  {t("instagramHistory.shown", { shown: format.number(media.length), total: format.number(mediaTotal) })}
                </p>
              )}
              {hasMoreMedia(media.length, mediaTotal) && (
                <button id="instagram-media-more" data-testid="instagram-media-more" type="button" onClick={() => void onShowMore()} disabled={loadingMore}>
                  {loadingMore ? t("instagramHistory.loadingMore") : t("instagramHistory.showMore")}
                </button>
              )}
            </>
          )}
        </>
      )}
      {status !== "connected" && lastErrorNote}
      {connection && status === "reauthorization_required" && canRead && (
        <HistoryPanel base={base} canSync={false} readOnly refreshKey={refreshKey} onFinished={() => void onHistoryFinished()} onMessage={onHistoryMessage} />
      )}
      {connection && connection.mode !== null && canRead && (
        <ClientLinks base={base} canConnect={canConnect} refreshKey={refreshKey} onLinkUsed={() => void onExternalChange()} />
      )}
    </section>
  );
}
