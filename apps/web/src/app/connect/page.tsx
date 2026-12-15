"use client";

import { useEffect, useRef, useState } from "react";
import { RateLimitNotice } from "@/components/connect-rate-limit";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { ApiError, api } from "@/lib/api";
import {
  type InspectOut,
  type LinkView,
  type StartOut,
  isLinkRateLimited,
  isRateLimited,
  keepForRetry,
  linkView,
  linkViewKey,
  takeRetryToken,
  tokenFromHash,
  viewForStartError,
} from "@/lib/client-link";
import { authorizationTarget } from "@/lib/instagram";

type Limit = { seconds: number | null; link: boolean };
type Phase = "reading" | "no_token" | "inspecting" | "shown";

/** Public page a client opens from the link the agency sent. No sign-in. The token
 * is read from the address fragment (which no server ever receives), kept in
 * memory and removed from the address bar; it is never logged. */
export default function ConnectPage() {
  const { t, format } = useLocale();
  const token = useRef<string | null>(null);
  const started = useRef(false);
  const [phase, setPhase] = useState<Phase>("reading");
  const [inspected, setInspected] = useState<InspectOut | null>(null);
  const [view, setView] = useState<LinkView>("invalid");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // Set when the API answered 429: nothing was changed, and how long to wait when it said.
  const [startLimit, setStartLimit] = useState<Limit | null>(null);
  const [inspectLimit, setInspectLimit] = useState<Limit | null>(null);

  useEffect(() => {
    // Strict mode runs effects twice in development: the fragment is read only once.
    if (started.current) return;
    started.current = true;
    const hash = window.location.hash;
    let found: string | null = null;
    if (hash) {
      found = tokenFromHash(hash);
      window.history.replaceState(window.history.state, "", window.location.pathname);
      if (!found) {
        setView("invalid");
        setPhase("shown");
        return;
      }
    } else {
      found = takeRetryToken();
    }
    if (!found) {
      setPhase("no_token");
      return;
    }
    token.current = found;
    inspect(found);
  }, []);

  function inspect(found: string) {
    setPhase("inspecting");
    setInspectLimit(null);
    setError(null);
    api<InspectOut>("/meta/client-link/inspect", { method: "POST", body: { token: found } })
      .then((answer) => {
        setInspected(answer);
        setView(linkView(answer));
      })
      .catch((caught) => {
        if (caught instanceof ApiError && isRateLimited(caught)) {
          setInspectLimit({ seconds: caught.retryAfter, link: false });
        } else {
          setError(caught);
        }
      })
      .finally(() => setPhase("shown"));
  }

  async function onContinue() {
    if (!token.current) return;
    setBusy(true);
    setError(null);
    setStartLimit(null);
    try {
      const answer = await api<StartOut>("/meta/client-link/start", { method: "POST", body: { token: token.current } });
      const target = authorizationTarget(answer.authorization_url);
      if (!target) throw new Error("unsafe authorization address");
      keepForRetry(token.current);
      window.location.assign(target);
    } catch (caught) {
      const refused = caught instanceof ApiError ? viewForStartError(caught.code) : null;
      if (caught instanceof ApiError && isRateLimited(caught)) {
        setStartLimit({ seconds: caught.retryAfter, link: isLinkRateLimited(caught.details) });
      } else if (refused) setView(refused);
      else setError(caught);
      setBusy(false);
    }
  }

  return (
    <section className="card card-narrow" aria-labelledby="connect-title">
      <h1 id="connect-title">{t("connect.title")}</h1>
      <p className="notice" role="note" data-testid="connect-read-only">
        {t("connect.readOnlyStatement")}
      </p>
      <ErrorMessage error={error} />
      {(phase === "reading" || phase === "inspecting") && <p className="muted">{t("connect.loading")}</p>}
      {phase === "no_token" && (
        <p className="muted" data-testid="connect-state" data-state="no_token">
          {t("connect.noToken")}
        </p>
      )}
      {phase === "shown" && inspectLimit && (
        <RateLimitNotice seconds={inspectLimit.seconds} onRetry={() => token.current && inspect(token.current)} />
      )}
      {phase === "shown" && view !== "ready" && !error && !inspectLimit && (
        <p className="alert" role="alert" data-testid="connect-state" data-state={view}>
          {t(linkViewKey(view))}
        </p>
      )}
      {phase === "shown" && view === "ready" && inspected && (
        <div data-testid="connect-ready">
          <p data-testid="connect-intro">
            {t("connect.intro", { organization: inspected.organization_name ?? "", brand: inspected.brand_name ?? "" })}
          </p>
          <p>
            <strong data-testid="connect-brand">{inspected.brand_name}</strong>
            {" · "}
            <span data-testid="connect-organization">{inspected.organization_name}</span>
          </p>
          <h2>{t("connect.permissionsTitle")}</h2>
          <ul>
            {(inspected.permissions ?? []).map((permission) => (
              <li key={permission}>{permission === "instagram_basic" || permission === "instagram_manage_insights" ? t(`connect.permission_${permission}`) : permission}</li>
            ))}
          </ul>
          {inspected.expires_at && <p className="muted">{t("connect.expiresOn", { date: format.dateTime(inspected.expires_at) })}</p>}
          {inspected.mode === "mock" && (
            <p className="notice" role="note" data-testid="connect-mock-notice">
              {t("connect.mockNotice")}
            </p>
          )}
          {startLimit && (
            <RateLimitNotice seconds={startLimit.seconds} link={startLimit.link} />
          )}
          <button id="connect-continue" data-testid="connect-continue" type="button" onClick={() => void onContinue()} disabled={busy}>
            {busy ? t("connect.continuing") : t("connect.continue")}
          </button>
        </div>
      )}
    </section>
  );
}
