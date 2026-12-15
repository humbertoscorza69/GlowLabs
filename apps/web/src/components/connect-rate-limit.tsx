"use client";

import { useLocale } from "@/i18n/LocaleProvider";
import { waitParts } from "@/lib/client-link";

/** The public pages' answer to a 429: nothing was changed, how long to wait when the server said,
 * and a way to try again. `link` is the per-link cap (too many attempts from this one link). */
export function RateLimitNotice({
  seconds,
  link = false,
  onRetry,
}: {
  seconds: number | null;
  link?: boolean;
  onRetry?: () => void;
}) {
  const { t } = useLocale();
  const wait = waitParts(seconds);
  return (
    <div className="alert" role="alert" data-testid="connect-rate-limited" data-wait={wait ? `${wait.n} ${wait.unit}` : ""}>
      <p>{t(link ? "connect.rateLimitedLink" : "connect.rateLimited")}</p>
      <p data-testid="connect-rate-limited-wait">
        {wait ? t("connect.waitAbout", { wait: t(`connect.wait_${wait.unit}`, { n: wait.n }) }) : t("connect.waitLater")}
      </p>
      {onRetry && (
        <p>
          <button id="connect-retry" data-testid="connect-retry" type="button" onClick={onRetry}>
            {t("connect.retry")}
          </button>
        </p>
      )}
    </div>
  );
}
