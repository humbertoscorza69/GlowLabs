/** Typed client for the GlowLabs API (through the same-origin proxy). */

export interface ErrorDetail {
  field: string;
  code: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly details: ErrorDetail[] = [],
  ) {
    super(code);
  }
}

export interface Membership {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  role: string;
  permissions: string[];
}

export interface Me {
  user: { id: string; email: string; display_name: string };
  csrf_token: string;
  memberships: Membership[];
}

export interface Brand {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  industry: string | null;
  description: string | null;
  audience: string | null;
  primary_locale: string | null;
  website_url: string | null;
  instagram_handle: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface Goal {
  id: string;
  brand_id: string;
  name: string;
  goal_type: string;
  metric: string;
  metric_label: string | null;
  data_source: string;
  unit: string;
  currency: string | null;
  direction: string;
  baseline_value: string | null;
  baseline_null_reason: string | null;
  target_value: string;
  starts_on: string;
  due_on: string;
  status: string;
  version: number;
}

export interface Budget {
  id: string;
  category: string;
  provider: string | null;
  period_month: string;
  currency: string;
  status: string;
  version: number;
  limit_amount: string;
  actual_settled: string;
  reserved_estimate: string;
  unresolved_estimate: string;
  available: string;
  over_limit: boolean;
  unresolved_count: number;
}

export interface BudgetReservation {
  id: string;
  status: string;
  currency: string;
  amount_reserved: string;
  actual_amount: string | null;
  description: string | null;
  resolution_reason: string | null;
  created_at: string;
}

export interface Asset {
  id: string;
  brand_id: string;
  original_filename: string;
  media_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export type JobStatus =
  | "queued"
  | "running"
  | "cancel_requested"
  | "retry_wait"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "dead_letter";

export const TERMINAL_STATUSES: JobStatus[] = ["succeeded", "failed", "cancelled", "dead_letter"];

export interface Job {
  id: string;
  brand_id: string;
  kind: string;
  schema_version: string;
  status: JobStatus;
  attempt: number;
  max_attempts: number;
  progress: number;
  progress_stage: string | null;
  error: { code: string } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface SnapshotIssue {
  field: string;
  code: string;
  severity: "error" | "warning";
}

export interface JobResult {
  job_id: string;
  schema_version: string;
  result_hash: string;
  created_at: string;
  result: {
    validation: { status: string; issues: SnapshotIssue[] };
    completeness: { percent: number };
    [key: string]: unknown;
  };
}

export interface AuditEvent {
  id: string;
  actor_label: string;
  action: string;
  entity_type: string;
  job_id: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

export interface UsageEvent {
  id: string;
  job_id: string;
  attempt: number;
  outcome: string;
  usage_source: string;
  duration_ms: number | null;
  cpu_user_ms: number | null;
  cpu_system_ms: number | null;
  peak_memory_bytes: number | null;
  resources_null_reason: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  tokens_null_reason: string | null;
  cost_amount: string | null;
  cost_currency: string | null;
  cost_null_reason: string | null;
  created_at: string;
}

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
    throw new ApiError(response.status, payload?.error?.code ?? "unknown", payload?.error?.details ?? []);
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
