/** Pure logic of the public client connection pages (/connect and /connect/result).
 * The token never goes to a query string or a log: it is read from the address
 * fragment, kept in memory and removed from the address bar. */

export interface InspectOut {
  status: string;
  organization_name?: string;
  brand_name?: string;
  expires_at?: string;
  mode?: "mock" | "live" | null;
  read_only?: boolean;
  permissions?: string[];
}

export interface StartOut {
  authorization_url: string;
  mode: string;
  expires_in_seconds: number;
}

export interface ResultOut {
  outcome: string;
  organization_name?: string;
  brand_name?: string;
  username?: string | null;
  accounts?: string[];
  connection_status?: string | null;
  read_only?: boolean;
  can_retry?: boolean;
}

const knownKey = (list: readonly string[], prefix: string, code: string | null | undefined): string | null =>
  code && list.includes(code) ? `${prefix}.${code}` : null;

/** What the page shows for an inspected link. */
export type LinkView = "ready" | "invalid" | "expired" | "revoked" | "used" | "not_configured";

const TOKEN = /^[A-Za-z0-9_-]{20,200}$/;
export const INSPECT_STATUSES = ["pending", "expired", "revoked", "used", "invalid"] as const;

/** The token of `location.hash` (with or without "#"), or null when it cannot be one. */
export function tokenFromHash(hash: string | null | undefined): string | null {
  const raw = (hash ?? "").replace(/^#/, "").trim();
  return TOKEN.test(raw) ? raw : null;
}

/** Which screen an inspect answer leads to. An unknown status is treated as invalid. */
export function linkView(inspected: Pick<InspectOut, "status" | "mode"> | null | undefined): LinkView {
  if (!inspected) return "invalid";
  if (inspected.status === "pending") return inspected.mode ? "ready" : "not_configured";
  if (inspected.status === "expired" || inspected.status === "revoked" || inspected.status === "used") {
    return inspected.status;
  }
  return "invalid";
}

/** Message key of the screen shown for a link that cannot be used (or is not ready). */
export const linkViewKey = (view: LinkView): string =>
  view === "not_configured" ? "connect.notConfigured" : `connect.${view}`;

/** Every word the callback can end with, plus "none" (no cookie, nothing found). The agency list
 * (instagram-history.ts) uses the same words; a unit test keeps both in step. */
export const RESULT_OUTCOMES = [
  "connected", "choose_account", "denied", "expired_state", "invalid_state", "link_revoked", "link_expired",
  "link_used", "missing_permission", "no_account", "failed", "wrong_browser", "pending", "awaiting_approval",
  "not_approved", "rate_limited", "none",
] as const;

/** Message key of a result outcome; null for an unknown word (the caller shows a generic message). */
export const resultKey = (outcome: string | null | undefined) => knownKey(RESULT_OUTCOMES, "connectResult", outcome);

/** Only a clean outcome word from the address is sent to the API as a label; everything else is ignored. */
export function outcomeFromSearch(search: string): string | null {
  const value = new URLSearchParams(search).get("outcome");
  return value && /^[a-z_]{1,40}$/.test(value) ? value : null;
}

/** The outcome to show: the server's answer wins; the address only fills in while it loads. The one
 * exception: a callback the server refused for its rate leaves nothing stored (the answer is "none" or
 * "pending"), and only the address knows why. */
export function shownOutcome(result: Pick<ResultOut, "outcome"> | null, fromAddress: string | null): string | null {
  if (result && fromAddress === "rate_limited" && (result.outcome === "none" || result.outcome === "pending")) {
    return "rate_limited";
  }
  return result?.outcome ?? fromAddress;
}

/** Accounts the result page may name: those of a choice, or what a waiting replacement would connect.
 * Always only what the server returned for this browser. */
export function shownAccounts(result: Pick<ResultOut, "outcome" | "accounts" | "username"> | null | undefined): string[] {
  if (!result) return [];
  if (result.outcome === "choose_account") return result.accounts ?? [];
  if (result.outcome === "awaiting_approval") return result.accounts?.length ? result.accounts : result.username ? [result.username] : [];
  return [];
}

/** Seconds of a Retry-After header (delay form only); null when absent or not a plausible number. */
export function parseRetryAfter(value: string | null | undefined): number | null {
  const text = (value ?? "").trim();
  return /^\d{1,7}$/.test(text) ? Math.max(1, Number(text)) : null;
}

/** The wait as a short amount and unit, rounded up: 45 -> 45 s, 61 -> 2 min, 3601 -> 2 h. */
export function waitParts(seconds: number | null | undefined): { n: number; unit: "s" | "min" | "h" } | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) return null;
  if (seconds <= 60) return { n: Math.ceil(seconds), unit: "s" };
  if (seconds <= 3600) return { n: Math.ceil(seconds / 60), unit: "min" };
  return { n: Math.ceil(seconds / 3600), unit: "h" };
}

/** A 429 with the code the API uses for its request limits. */
export const isRateLimited = (error: { status?: number; code?: string } | null | undefined): boolean =>
  error?.status === 429 && error.code === "rate_limited";

/** The per-link cap (too many authorizations started from one link in an hour) versus the general rate. */
export const isLinkRateLimited = (details: readonly { code: string }[] | null | undefined): boolean =>
  Boolean(details?.some((detail) => detail.code === "link_rate_limited"));

export function isConnected(result: Pick<ResultOut, "outcome" | "username"> | null | undefined): boolean {
  return result?.outcome === "connected" && Boolean(result.username);
}

/** The retry button goes back to the start page, which reuses the token kept in this tab's sessionStorage (see keepForRetry); only the server decides whether a retry is possible. */
export function canTryAgain(result: Pick<ResultOut, "can_retry"> | null | undefined): boolean {
  return result?.can_retry === true;
}

/** Pages that need no session: the client opens them from a link. */
export function isPublicPath(pathname: string | null | undefined): boolean {
  const path = pathname ?? "";
  return path === "/connect" || path.startsWith("/connect/");
}

/** The screen a refused start leads to; null when the error is something else to report as an error. */
export function viewForStartError(code: string | null | undefined): LinkView | null {
  switch (code) {
    case "invitation_not_found":
      return "invalid";
    case "invitation_expired":
      return "expired";
    case "invitation_revoked":
      return "revoked";
    case "invitation_used":
      return "used";
    case "meta_not_configured":
      return "not_configured";
    default:
      return null;
  }
}

/** Tab-scoped copy of the token, kept only between "Continue" and the result page so "Try again" can
 * start over. It is never put in an address and is removed as soon as the link cannot be retried. */
const RETRY_KEY = "glowlabs_connect_retry";

export function keepForRetry(token: string): void {
  try {
    window.sessionStorage.setItem(RETRY_KEY, token);
  } catch {
    /* storage unavailable: the person opens the original link again */
  }
}

export function takeRetryToken(): string | null {
  try {
    return tokenFromHash(window.sessionStorage.getItem(RETRY_KEY));
  } catch {
    return null;
  }
}

export function forgetRetry(): void {
  try {
    window.sessionStorage.removeItem(RETRY_KEY);
  } catch {
    /* nothing to clear */
  }
}
