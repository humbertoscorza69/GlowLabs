/** Pure logic of the agency's decision on a connection a client asked to replace
 * (no browser, no React). The server only sends a pending replacement to members
 * allowed `instagram:connect`; the checks here are for the screen, not for access. */
import type { components } from "./api-types.gen";

export type PendingReplacement = components["schemas"]["InstagramPendingReplacement"];

/** The 409 codes of approve and reject. Each has a sentence under `errors.` in both catalogs. */
export const REPLACEMENT_ERRORS = [
  "replacement_not_pending", "replacement_expired", "connection_changed", "instagram_import_active",
] as const;

/** Message key of a refusal; null for any other code (the generic error text is used). */
export const replacementErrorKey = (code: string | null | undefined): string | null =>
  code && (REPLACEMENT_ERRORS as readonly string[]).includes(code) ? `errors.${code}` : null;

/** After these the replacement is gone or the connection is not what the client saw: look again. */
export const refusalChangesState = (code: string | null | undefined): boolean => replacementErrorKey(code) !== null;

/** Usernames the client authorized, in the order the server sent them. */
export const proposedUsernames = (replacement: Pick<PendingReplacement, "proposed_accounts">): string[] =>
  replacement.proposed_accounts.map((account) => account.username);

/** What approving deletes: the posts and imports stored for the current account. */
export function deletionScope(replacement: Pick<PendingReplacement, "media_to_delete" | "imports_to_delete">): {
  media: number;
  imports: number;
  anything: boolean;
} {
  const media = Math.max(0, replacement.media_to_delete);
  const imports = Math.max(0, replacement.imports_to_delete);
  return { media, imports, anything: media > 0 || imports > 0 };
}

/** The panel is shown to a member who may decide, and only while the server still reports a replacement. */
export const showReplacement = (
  replacement: PendingReplacement | null | undefined,
  canConnect: boolean,
): replacement is PendingReplacement => canConnect && Boolean(replacement);

/** True once the time to decide has passed (the server also refuses it with `replacement_expired`). */
export const replacementExpired = (replacement: Pick<PendingReplacement, "expires_at">, now: number = Date.now()): boolean =>
  Date.parse(replacement.expires_at) <= now;
