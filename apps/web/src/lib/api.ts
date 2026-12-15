/** Typed client for the GlowLabs API (through the same-origin proxy). */
import type { components } from "./api-types.gen";
import { parseRetryAfter } from "./client-link";

export interface ErrorDetail {
  field: string;
  code: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly details: ErrorDetail[] = [],
    /** Seconds from the Retry-After header of a 429, when the server sent one. */
    readonly retryAfter: number | null = null,
  ) {
    super(code);
  }
}

// Response shapes come from the backend's OpenAPI contract (contracts/openapi.json).
// Regenerate with scripts\contract.ps1; a stale file fails the test suite.
type Schemas = components["schemas"];

export type Membership = Schemas["MembershipOut"];
export type Me = Schemas["MeOut"];
export type Brand = Schemas["BrandOut"];
export type Goal = Schemas["GoalOut"];
export type Budget = Schemas["BudgetOut"];
export type BudgetReservation = Schemas["ReservationOut"];
export type Asset = Schemas["AssetOut"];
export type Job = Schemas["JobOut"];
export type JobStatus = Job["status"];
export type AuditEvent = Schemas["AuditEventOut"];
export type UsageEvent = Schemas["UsageEventOut"];
export type Member = Schemas["MemberOut"];
export type MemberList = Schemas["MemberList"];
export type Role = Member["role"];
export type Invitation = Schemas["InvitationOut"];
export type InvitationCreated = Schemas["InvitationCreated"];
export type InvitationPreview = Schemas["InvitationPreview"];
export type InvitationAccepted = Schemas["InvitationAccepted"];

export const TERMINAL_STATUSES: JobStatus[] = ["succeeded", "failed", "cancelled", "dead_letter"];

export interface SnapshotIssue {
  field: string;
  code: string;
  severity: "error" | "warning";
}

/** The contract types "result" as an open object; its shape depends on
 * "schema_version". These are the parts the UI reads: validation and
 * completeness for brand_snapshot.v1; title, points and synthetic for
 * structured_summary.v1. */
export type JobResult = Omit<Schemas["JobResultOut"], "result"> & {
  result: {
    validation?: { status: string; issues: SnapshotIssue[] };
    completeness?: { percent: number };
    title?: string;
    points?: string[];
    synthetic?: boolean;
    [key: string]: unknown;
  };
};

let csrfToken = "";

export function setCsrfToken(token: string): void {
  csrfToken = token;
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; headers?: Record<string, string> } = {},
): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { accept: "application/json", ...options.headers };
  if (options.body !== undefined) headers["content-type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["x-csrf-token"] = csrfToken;

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  return parse<T>(response);
}

async function parse<T>(response: Response): Promise<T> {
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, payload?.error?.code ?? "unknown", payload?.error?.details ?? [], parseRetryAfter(response.headers.get("retry-after")));
  }
  return payload as T;
}

/** Upload one file as the raw request body. The name travels in a header and
 * is stored as a label only; the server decides the type from the content. */
export async function uploadFile<T>(path: string, file: File): Promise<T> {
  const headers: Record<string, string> = {
    accept: "application/json",
    "content-type": file.type || "application/octet-stream",
    "x-filename": encodeURIComponent(file.name),
  };
  if (csrfToken) headers["x-csrf-token"] = csrfToken;
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: "POST",
      headers,
      body: file,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  return parse<T>(response);
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}
