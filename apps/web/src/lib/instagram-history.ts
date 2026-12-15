/** Pure logic of the history import and the client connection links of a brand
 * (no browser, no React). Shapes follow the API contract of schema 0016; they
 * are declared here because they are not in the generated types yet. */

export interface ImportOut {
  id: string;
  status: string;
  pause_reason: string | null;
  error_code: string | null;
  job_id: string | null;
  job_status: string | null;
  runs: number;
  item_limit: number | null;
  page_size: number | null;
  exhausted: boolean;
  pages_done: number;
  run_items: number;
  items_seen: number;
  items_new: number;
  items_updated: number;
  items_skipped: number;
  rate_limit_hits: number;
  provider_media_count: number | null;
  oldest_posted_at: string | null;
  newest_posted_at: string | null;
  progress_percent: number | null;
  resumable: boolean;
  created_at: string;
  started_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
}

export interface UnavailableRow {
  metric: string;
  reason: string;
  count: number;
}

export interface Gap {
  code: string;
  count: number | null;
}

export interface CoverageOut {
  stored_total: number;
  oldest_posted_at: string | null;
  newest_posted_at: string | null;
  provider_media_count: number | null;
  by_product_type: Record<string, number>;
  unavailable: UnavailableRow[];
  gaps: Gap[];
}

export interface HistoryView {
  import: ImportOut | null;
  coverage: CoverageOut;
}

export interface LinkItem {
  id: string;
  status: string;
  created_at: string;
  expires_at: string;
  opened_at: string | null;
  used_at: string | null;
  revoked_at: string | null;
  last_outcome: string | null;
  last_outcome_at: string | null;
}

export interface LinkCreated {
  id: string;
  status: string;
  url: string;
  expires_at: string;
  created_at: string;
}

export const IMPORT_STATUSES = [
  "queued", "running", "waiting", "paused", "completed", "cancelled", "failed",
] as const;
export const PAUSE_REASONS = ["item_limit", "attempts_exhausted"] as const;
export const GAP_CODES = [
  "not_exhausted", "provider_count_mismatch", "provider_limit_10k", "insights_older_than_retention",
  "insights_permission_not_granted", "items_skipped", "never_imported",
] as const;
export const LINK_STATUSES = ["pending", "used", "expired", "revoked"] as const;
/** Outcomes of a client authorization (shared by the link list and the public result page). */
export const LINK_OUTCOMES = [
  "connected", "choose_account", "denied", "expired_state", "invalid_state", "link_revoked", "link_expired",
  "link_used", "missing_permission", "no_account", "failed", "wrong_browser", "pending", "awaiting_approval",
] as const;
export const EXPIRY_CHOICES_HOURS = [24, 72, 168] as const;
export const MAX_ITEMS_LIMIT = 10000;
/** The media list loads this many posts at a time. */
export const MEDIA_PAGE = 25;

const includes = (list: readonly string[], value: unknown): boolean =>
  typeof value === "string" && list.includes(value);

/** `prefix.code` when the code is known, otherwise null: the caller shows the code itself. */
export function knownKey(list: readonly string[], prefix: string, code: string | null | undefined): string | null {
  return code && includes(list, code) ? `${prefix}.${code}` : null;
}

export const importStatusKey = (status: string | null | undefined) =>
  knownKey(IMPORT_STATUSES, "instagramImportStatus", status);
export const pauseReasonKey = (reason: string | null | undefined) => knownKey(PAUSE_REASONS, "instagramPause", reason);
export const gapKey = (code: string | null | undefined) => knownKey(GAP_CODES, "instagramGaps", code);
export const linkStatusKey = (status: string | null | undefined) =>
  knownKey(LINK_STATUSES, "instagramLinkStatus", status);
export const linkOutcomeKey = (outcome: string | null | undefined) =>
  knownKey(LINK_OUTCOMES, "instagramLinkOutcomes", outcome);

/** Reasons a number is unavailable (the same codes as the posts table). */
const UNAVAILABLE = ["not_returned_by_api", "permission_not_granted", "not_supported_for_media_type", "request_failed"];
export const unavailableReasonKey = (reason: string | null | undefined) =>
  knownKey(UNAVAILABLE, "instagramUnavailable", reason);

/** The statuses in which the import is still moving and must be polled. */
export function importIsActive(status: string | null | undefined): boolean {
  return status === "queued" || status === "running" || status === "waiting";
}

/** Whole percent 0..100, or null when the provider count is unknown (never invented). */
export function importPercent(imported: Pick<ImportOut, "progress_percent" | "status" | "exhausted">): number | null {
  const raw = imported.progress_percent;
  if (typeof raw !== "number" || !Number.isFinite(raw)) return imported.exhausted ? 100 : null;
  return Math.min(100, Math.max(0, Math.round(raw)));
}

/** Resume is offered only when the server says the import can continue and nothing is running. */
export function canResume(imported: Pick<ImportOut, "resumable" | "status"> | null | undefined): boolean {
  return Boolean(imported?.resumable) && !importIsActive(imported?.status);
}

/** A failed import caused by a connection that no longer works: authorize again. */
export function needsReauthorization(imported: Pick<ImportOut, "status" | "error_code"> | null | undefined): boolean {
  return imported?.status === "failed" && imported.error_code === "meta_token_invalid";
}

export type MaxItems = { ok: true; value: number | undefined } | { ok: false };

/** Optional field: empty means "use the default"; otherwise a whole number 1..10000. */
export function parseMaxItems(text: string): MaxItems {
  const trimmed = text.trim();
  if (trimmed === "") return { ok: true, value: undefined };
  if (!/^\d{1,6}$/.test(trimmed)) return { ok: false };
  const value = Number(trimmed);
  return value >= 1 && value <= MAX_ITEMS_LIMIT ? { ok: true, value } : { ok: false };
}

/** Body of POST /history: only the optional limit (the server resumes or restarts by itself). */
export function startBody(maxItems: number | undefined): { max_items?: number } {
  return maxItems === undefined ? {} : { max_items: maxItems };
}

export interface GapLine {
  code: string;
  count: number | null;
  key: string | null;
}

/** One line per gap code, in the order the API sent them. */
export function gapLines(coverage: Pick<CoverageOut, "gaps"> | null | undefined): GapLine[] {
  return (coverage?.gaps ?? []).map((gap) => ({ code: gap.code, count: gap.count ?? null, key: gapKey(gap.code) }));
}

/** Rows of the unavailable-metrics table; the count is always a number. */
export function unavailableRows(coverage: Pick<CoverageOut, "unavailable"> | null | undefined): UnavailableRow[] {
  return (coverage?.unavailable ?? []).filter((row) => typeof row.count === "number");
}

/** Only a pending link can be revoked. */
export function linkCanRevoke(link: Pick<LinkItem, "status">): boolean {
  return link.status === "pending";
}

export function expiryHours(value: string): number {
  const hours = Number(value);
  return (EXPIRY_CHOICES_HOURS as readonly number[]).includes(hours) ? hours : 72;
}

/** True while the list is shorter than the total the server reports. */
export function hasMoreMedia(loaded: number, total: number | null | undefined): boolean {
  return typeof total === "number" && loaded < total;
}
