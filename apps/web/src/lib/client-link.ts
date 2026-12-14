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
  "link_used", "missing_permission", "no_account", "failed", "wrong_browser", "pending", "none",
] as const;

/** Message key of a result outcome; null for an unknown word (the caller shows a generic message). */
export const resultKey = (outcome: string | null | undefined) => knownKey(RESULT_OUTCOMES, "connectResult", outcome);

/** Only a clean outcome word from the address is sent to the API as a label; everything else is ignored. */
export function outcomeFromSearch(search: string): string | null {
  const value = new URLSearchParams(search).get("outcome");
  return value && /^[a-z_]{1,40}$/.test(value) ? value : null;
}

/** The outcome to show: the server's answer wins; the address only fills in while it loads. */
export function shownOutcome(result: Pick<ResultOut, "outcome"> | null, fromAddress: string | null): string | null {
  return result?.outcome ?? fromAddress;
}

export function isConnected(result: Pick<ResultOut, "outcome" | "username"> | null | undefined): boolean {
  return result?.outcome === "connected" && Boolean(result.username);
}

/** The retry button goes back to the start page; the token is not kept, so the person opens the link again. */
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
