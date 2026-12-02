/** The parts of an evidence_brief.v1 result the UI reads. The API types a
 * job result as an open object; `asBrief` checks the shape before rendering. */

export interface BriefGoal {
  id: string;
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
}

export interface BriefObservation {
  id: string;
  account: string;
  opening: string;
  format: string;
  duration_seconds: number;
  metrics: { views: number | null };
  relative_performance: { views_vs_account_median: number | null; null_reason: string | null };
}

export interface EvidenceBrief {
  synthetic: boolean;
  generator: string;
  goal: BriefGoal;
  evidence: {
    set_id: string;
    synthetic: boolean;
    collection: { note: string };
    reference_accounts: { ref: string; label: string }[];
    observations: BriefObservation[];
  };
  analysis: {
    observed: { id: string; statement: string; based_on: string[] }[];
    hypotheses: {
      id: string;
      statement: string;
      supported_by: string[];
      confidence: string;
      why_it_may_be_wrong: string[];
    }[];
    missing_evidence: string[];
    not_claimed: string[];
  };
  brief: {
    from_insight: string;
    working_title: string;
    hook: { seconds: string; visual: string; text_overlay: string };
    beats: { order: number; seconds: string; what: string }[];
    suggested_shots: string[];
    cta: { spoken: string; on_screen: string; destination: string };
    evaluation: {
      primary: { metric: string; source: string; method: string; success_threshold: string };
      diagnostics: string[];
      what_does_not_count: string;
      tests_hypothesis: string;
    };
  };
}

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The result as a brief, or null when it is not one (never throws). */
export function asBrief(schemaVersion: string | undefined, result: unknown): EvidenceBrief | null {
  if (schemaVersion !== "evidence_brief.v1" || !isObject(result)) return null;
  const { goal, evidence, analysis, brief } = result;
  if (!isObject(goal) || !isObject(evidence) || !isObject(analysis) || !isObject(brief)) return null;
  if (!Array.isArray(evidence.observations) || !Array.isArray(analysis.hypotheses)) return null;
  if (!Array.isArray(brief.beats) || !isObject(brief.hook) || !isObject(brief.cta)) return null;
  if (!isObject(brief.evaluation) || !isObject(brief.evaluation.primary)) return null;
  return result as unknown as EvidenceBrief;
}

/** Codes of provider errors that the built-in fake produces on purpose. */
const PROVIDER_ERRORS = ["auth_required", "rate_limited", "provider_timeout", "provider_unavailable", "invalid_output"];

/** True when a job's error was produced by the fake provider: a simulated
 * failure that needs no action. A real provider's error is never simulated. */
export function isSimulatedFailure(job: { error?: Record<string, unknown> | null; input?: Record<string, unknown> }): boolean {
  const error = job.error;
  if (!error || typeof error.code !== "string" || !PROVIDER_ERRORS.includes(error.code)) return false;
  if (typeof error.provider === "string") return error.provider === "fake";
  // Jobs recorded before the provider was stored with the error: the fake's
  // simulated-outcome controls exist only in fake runs.
  return typeof job.input?.fake_behavior === "string";
}
