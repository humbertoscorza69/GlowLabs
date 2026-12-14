"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ErrorMessage } from "@/components/ui";
import { useLocale } from "@/i18n/LocaleProvider";
import { api } from "@/lib/api";
import {
  type ResultOut,
  canTryAgain,
  forgetRetry,
  isConnected,
  outcomeFromSearch,
  resultKey,
  shownOutcome,
} from "@/lib/client-link";

/** Public page the client lands on after Instagram. The cookie set when the
 * authorization started tells the API which link this browser used. */
export default function ConnectResultPage() {
  const { t, tCode } = useLocale();
  const router = useRouter();
  const started = useRef(false);
  const [result, setResult] = useState<ResultOut | null>(null);
  const [fromAddress, setFromAddress] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    setFromAddress(outcomeFromSearch(window.location.search));
    api<ResultOut>("/meta/client-link/result")
      .then((answer) => {
        setResult(answer);
        // Nothing left to retry: the copy kept in this tab is no longer needed.
        if (!canTryAgain(answer)) forgetRetry();
      })
      .catch((caught) => setError(caught))
      .finally(() => setLoading(false));
  }, []);

  const outcome = shownOutcome(result, fromAddress);
  const key = resultKey(outcome);
  const connected = isConnected(result);
  const accounts = result?.accounts ?? [];

  return (
    <section className="card card-narrow" aria-labelledby="connect-result-title">
      <h1 id="connect-result-title">{t("connect.resultTitle")}</h1>
      <p className="notice" role="note" data-testid="connect-read-only">
        {t("connect.readOnlyStatement")}
      </p>
      <ErrorMessage error={error} />
      {loading && <p className="muted">{t("connect.loadingResult")}</p>}
      {!loading && outcome && (
        <div data-testid="connect-result" data-outcome={outcome} aria-live="polite">
          {connected && (
            <h2 data-testid="connect-connected-title">
              {t("connect.connectedTitle", { username: result?.username ?? "", brand: result?.brand_name ?? "" })}
            </h2>
          )}
          <p data-testid="connect-result-message">{key ? t(key) : `${t("connect.unknownResult")} (${outcome})`}</p>
          {result?.brand_name && !connected && (
            <p className="muted">
              <span data-testid="connect-brand">{result.brand_name}</span>
              {result.organization_name ? ` · ${result.organization_name}` : ""}
            </p>
          )}
          {result?.connection_status && (
            <p data-testid="connect-status" data-status={result.connection_status}>
              <strong>{t("connect.statusLabel")}:</strong>{" "}
              {tCode("connectStatus", result.connection_status)}
            </p>
          )}
          {outcome === "choose_account" && accounts.length > 0 && (
            <div data-testid="connect-accounts">
              <h2>{t("connect.accountsTitle")}</h2>
              <ul>
                {accounts.map((account) => (
                  <li key={account}>@{account}</li>
                ))}
              </ul>
              <p className="muted">{t("connect.accountsNote")}</p>
            </div>
          )}
          {canTryAgain(result) && (
            <p>
              <button id="connect-try-again" data-testid="connect-try-again" type="button" onClick={() => router.push("/connect")}>
                {t("connect.tryAgain")}
              </button>
            </p>
          )}
        </div>
      )}
    </section>
  );
}
