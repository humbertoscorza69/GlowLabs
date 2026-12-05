/** Pure logic of the simulated conversations section (no browser, no React).
 * Every comment here is invented: nothing is read from or sent to Instagram. */
import type { components } from "./api-types.gen";

type Schemas = components["schemas"];
export type SyntheticComment = Schemas["SyntheticCommentCreate"];
export type ConversationEvent = Schemas["ConversationEventOut"];
export type ConversationSubmitted = Schemas["ConversationEventSubmitted"];
export type ConversationTrace = Schemas["ConversationTrace"];
export type ConversationOutcome = NonNullable<ConversationEvent["outcome"]>;

export const DEMO_POST_ID = "post-demo-1";
export const DEFAULT_USERNAME = "ana.cliente";
export const DEFAULT_TEXT = "What is the PRICE?";
export const DEFAULT_AGE_HOURS = "1";

export interface ConversationForm {
  username: string;
  text: string;
  messagingEnabled: boolean;
  /** As typed; parsed when the payload is built. */
  ageHours: string;
}

export const DEFAULT_FORM: ConversationForm = {
  username: DEFAULT_USERNAME,
  text: DEFAULT_TEXT,
  messagingEnabled: true,
  ageHours: DEFAULT_AGE_HOURS,
};

/** A non-negative finite number from the text field, or null. */
export function parseAgeHours(value: string): number | null {
  const trimmed = value.trim().replace(",", ".");
  if (trimmed === "") return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

/** The ids of one invented event. `random` is injectable for tests. */
export function newEventIds(random: () => string = () => Math.random().toString(36).slice(2, 10)) {
  return { externalEventId: `evt-${random()}`, commentId: `c-${random()}` };
}

/** The request body for one invented comment, or null when the form is not
 * valid (empty username or text, or a comment age that is not a number >= 0). */
export function buildPayload(
  form: ConversationForm,
  ids: { externalEventId: string; commentId: string },
): SyntheticComment | null {
  const username = form.username.trim();
  const text = form.text.trim();
  const age = parseAgeHours(form.ageHours);
  if (!username || !text || age === null) return null;
  return {
    external_event_id: ids.externalEventId,
    post_id: DEMO_POST_ID,
    comment_id: ids.commentId,
    author_id: `user-${username}`,
    author_username: username,
    text,
    eligibility: { messaging_enabled: form.messagingEnabled, comment_age_hours: age, commenter_is_account: false },
  };
}

/** Catalog key of an event's outcome (null means the job has not finished). */
export function outcomeKey(outcome: ConversationEvent["outcome"] | undefined): string {
  return `conversationOutcomes.${outcome ?? "pending"}`;
}

/** Catalog key of a denial reason; unknown reasons fall back to a generic one. */
export function denialKey(reason: string | null | undefined): string {
  const known = ["eligibility_missing", "self_comment", "messaging_not_enabled", "comment_too_old", "reply_empty", "reply_too_long"];
  return reason && known.includes(reason) ? `denialReasons.${reason}` : "denialReasons.unknown";
}

/** Newest first, without changing the input. */
export function newestFirst<T extends { created_at: string }>(events: T[]): T[] {
  return [...events].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
}

/** True while any event is still waiting for its job. */
export function needsPolling(events: { outcome: string | null }[] | null): boolean {
  return events !== null && events.some((event) => event.outcome === null);
}

/** True when the response says the same event or comment was already stored. */
export function isDuplicate(response: { duplicate?: boolean }): boolean {
  return response.duplicate === true;
}
