"use client";

import { useState } from "react";
import { useLocale } from "@/i18n/LocaleProvider";
import {
  type PendingReplacement,
  deletionScope,
  proposedUsernames,
  replacementExpired,
} from "@/lib/instagram-replacement";

/** A client authorized a different account from a link while the brand is already connected.
 * Nothing changed yet: the current connection stays until a member approves. The panel says
 * who is connected now, what the client authorized, and what approving deletes. */
export function ReplacementPanel({
  replacement,
  busy,
  onApprove,
  onReject,
}: {
  replacement: PendingReplacement;
  busy: "" | "approve" | "reject" | string;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
}) {
  const { t, tCode, format } = useLocale();
  const [confirming, setConfirming] = useState(false);
  const scope = deletionScope(replacement);
  const expired = replacementExpired(replacement);
  const current = replacement.current_username ? `@${replacement.current_username}` : t("instagramReplacement.currentUnknown");
  const proposed = proposedUsernames(replacement);
  const working = busy === "approve" || busy === "reject";

  return (
    <div
      id="instagram-replacement"
      data-testid="replacement-panel"
      className="alert"
      role="region"
      aria-labelledby="instagram-replacement-title"
    >
      <h3 id="instagram-replacement-title">{t("instagramReplacement.title")}</h3>
      <p>{t("instagramReplacement.intro")}</p>
      <dl className="facts">
        <dt>{t("instagramReplacement.current")}</dt>
        <dd data-testid="replacement-current">
          {current}
          {replacement.current_status && <> · {tCode("connectStatus", replacement.current_status)}</>}
        </dd>
        <dt>{t("instagramReplacement.proposed")}</dt>
        <dd data-testid="replacement-proposed">{proposed.map((name) => `@${name}`).join(", ")}</dd>
        <dt>{t("instagramReplacement.requestedAt")}</dt>
        <dd data-testid="replacement-requested">{format.dateTime(replacement.requested_at)}</dd>
        <dt>{t("instagramReplacement.expiresAt")}</dt>
        <dd data-testid="replacement-expires">{format.dateTime(replacement.expires_at)}</dd>
      </dl>
      {replacement.needs_account_choice && <p>{t("instagramReplacement.choiceNote")}</p>}
      <p data-testid="replacement-warning">
        <strong>{t("instagramReplacement.warningTitle")}</strong>{" "}
        {scope.anything
          ? t("instagramReplacement.warning", {
              account: current,
              media: format.number(scope.media),
              imports: format.number(scope.imports),
            })
          : t("instagramReplacement.warningNothing", { account: current })}{" "}
        {t("instagramReplacement.rejectNote")}
      </p>
      {expired && <p data-testid="replacement-expired">{t("instagramReplacement.expired")}</p>}

      {!confirming && (
        <div className="row">
          <button
            id="instagram-replacement-approve"
            data-testid="replacement-approve"
            type="button"
            className="button-danger"
            onClick={() => setConfirming(true)}
            disabled={working || expired}
          >
            {t("instagramReplacement.approve")}
          </button>
          <button
            id="instagram-replacement-reject"
            data-testid="replacement-reject"
            type="button"
            onClick={() => onReject(replacement.id)}
            disabled={working}
          >
            {busy === "reject" ? t("instagramReplacement.rejecting") : t("instagramReplacement.reject")}
          </button>
        </div>
      )}
      {confirming && (
        <div className="notice" role="alertdialog" aria-labelledby="instagram-replacement-confirm-title" data-testid="replacement-confirm-box">
          <p id="instagram-replacement-confirm-title">
            <strong>{t("instagramReplacement.confirmTitle", { account: proposed.length === 1 ? `@${proposed[0]}` : t("instagramReplacement.theNewAccounts") })}</strong>
          </p>
          <p>{t("instagramReplacement.confirmBody", { account: current })}</p>
          <div className="row">
            <button
              id="instagram-replacement-approve-confirm"
              data-testid="replacement-approve-confirm"
              type="button"
              className="button-danger"
              onClick={() => onApprove(replacement.id)}
              disabled={working}
            >
              {busy === "approve" ? t("instagramReplacement.approving") : t("instagramReplacement.approveConfirm")}
            </button>
            <button
              id="instagram-replacement-approve-cancel"
              data-testid="replacement-approve-cancel"
              type="button"
              onClick={() => setConfirming(false)}
              disabled={working}
            >
              {t("instagram.cancel")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
