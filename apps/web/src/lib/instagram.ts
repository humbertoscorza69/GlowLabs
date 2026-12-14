/** Pure logic of the read-only Instagram section (no browser, no React).
 * GlowLabs only reads the profile and recent posts; nothing is published. */
import type { components } from "./api-types.gen";

type Schemas = components["schemas"];
export type InstagramConnection = Schemas["InstagramConnectionOut"];
export type InstagramMedia = Schemas["InstagramMediaOut"];
export type InstagramStatus = InstagramConnection["status"];

/** What the server puts in `?instagram=` after the authorization. */
export const OUTCOMES = [
  "connected", "choose_account", "denied", "expired_state", "invalid_state", "forbidden",
  "missing_permission", "no_account", "failed", "not_configured",
] as const;

export const UNAVAILABLE_REASONS = [
  "not_returned_by_api", "permission_not_granted", "not_supported_for_media_type", "request_failed",
] as const;

export const SYNC_ERRORS = [
  "meta_token_invalid", "meta_rate_limited", "meta_permission_missing", "meta_unavailable",
  "meta_request_rejected", "instagram_not_connected", "meta_mode_mismatch", "meta_token_unreadable",
] as const;

/** Columns of the media table: label key suffix and the name the API uses. */
export const METRIC_COLUMNS = [
  { id: "likes", metric: "like_count" },
  { id: "comments", metric: "comments_count" },
  { id: "reach", metric: "reach" },
  { id: "views", metric: "views" },
  { id: "saved", metric: "saved" },
  { id: "shares", metric: "shares" },
  { id: "interactions", metric: "total_interactions" },
] as const;

export const PROFILE_COUNTS = [
  { id: "followers", field: "followers_count" },
  { id: "following", field: "follows_count" },
  { id: "posts", field: "media_count" },
] as const;

const includes = (list: readonly string[], value: unknown): boolean =>
  typeof value === "string" && list.includes(value);

/** Message key for the `?instagram=` value. An unknown value never reaches
 * the screen as text: it maps to a generic message. Null when absent. */
export function outcomeKey(raw: string | null | undefined): string | null {
  if (raw === null || raw === undefined || raw === "") return null;
  return includes(OUTCOMES, raw) ? `instagramOutcomes.${raw}` : "instagramOutcomes.unknown";
}

/** True for outcomes that mean the connection is now usable or progressing. */
export function outcomeIsPositive(raw: string | null | undefined): boolean {
  return raw === "connected" || raw === "choose_account";
}

/** Message key of a sync error code; unknown codes are shown raw by the caller. */
export function errorKey(code: string | null | undefined): string | null {
  return code && includes(SYNC_ERRORS, code) ? `instagramErrors.${code}` : null;
}

/** Message key for why a number is missing. */
export function reasonKey(reason: string | null | undefined): string {
  return includes(UNAVAILABLE_REASONS, reason) ? `instagramUnavailable.${reason}` : "instagramUnavailable.unknown";
}

export type Cell = { kind: "value"; value: number } | { kind: "unavailable"; reason: string };

function cellOf(value: unknown, reason: string | undefined): Cell {
  if (typeof value === "number" && Number.isFinite(value)) return { kind: "value", value };
  return { kind: "unavailable", reason: reason ?? "not_returned_by_api" };
}

/** One metric of one media: a number, or the reason it is missing (never 0). */
export function metricCell(media: Pick<InstagramMedia, "metrics" | "unavailable">, metric: string): Cell {
  return cellOf(media.metrics[metric], media.unavailable[metric]);
}

/** One count of the profile block: a number, or the reason it is missing. */
export function profileCell(profile: InstagramConnection["profile"], field: string): Cell {
  if (!profile) return { kind: "unavailable", reason: "not_returned_by_api" };
  const unavailable = profile.unavailable;
  const reasons = typeof unavailable === "object" && unavailable !== null
    ? (unavailable as Record<string, string>) : {};
  return cellOf(profile[field], reasons[field]);
}

export type ExpiryLabel =
  | { key: "instagram.expiresOn"; date: string }
  | { key: "instagram.neverExpires" | "instagram.expiryUnknown"; date: null };

/** How to describe when the authorization ends. */
export function expiryLabel(connection: Pick<InstagramConnection, "token_expires_at" | "token_expiry_known">): ExpiryLabel {
  if (connection.token_expires_at) return { key: "instagram.expiresOn", date: connection.token_expires_at };
  return connection.token_expiry_known
    ? { key: "instagram.neverExpires", date: null }
    : { key: "instagram.expiryUnknown", date: null };
}

/** The states in which the brand can be (re)connected. */
export function canStartConnect(status: InstagramStatus): boolean {
  return status === "not_connected" || status === "disconnected" || status === "reauthorization_required";
}

/** True while a sync job has not finished. */
export function syncIsActive(status: string | null | undefined): boolean {
  return status === "queued" || status === "running" || status === "retry_wait" || status === "cancel_requested";
}

/** Caption cut to `max` characters, with an ellipsis when it was cut. */
export function truncate(text: string | null | undefined, max = 80): string {
  if (!text) return "";
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

/** Only an http(s) link is rendered as a link. */
export function safeLink(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** Where the browser may be sent to authorize: a same-origin path or an http(s) URL. */
export function authorizationTarget(url: string | null | undefined): string | null {
  if (!url) return null;
  if (url.startsWith("/") && !url.startsWith("//") && !url.includes("\\")) return url;
  return safeLink(url);
}
