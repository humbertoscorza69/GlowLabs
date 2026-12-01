# F2-01 proposal — AI provider interface and deterministic fake

Status: **proposal for review, nothing implemented.** Written in session
2026-12-01-04. Fixtures: [f2-01-fixtures.json](f2-01-fixtures.json).

## Why this is a proposal and not code

`BACKLOG.md` lists F2-01 as depending on **F1-07** and **F0-08**, and every
task of a phase also depends on the exit gate of the previous phase.

| Dependency | State on 2026-12-01 | Blocks |
| --- | --- | --- |
| F1-07 (VS-01 integrated and accepted) | BLOCKED (partial): real Safari, clean-machine install, reboot, owner decisions | starting phase 2 implementation |
| F0-08 (AI plans, execution principal, terms of use) | BLOCKED: needs the owner | anything that touches a real provider (F2-02); not the fake |

The fake itself needs nothing from F0-08. If the owner or Codex decides that
the offline part of F2-01 may start before VS-01 closes, this document is
the specification to build from; the acceptance cases below are written so
they can become tests one to one.

## Scope

In: one provider interface, typed errors, a deterministic fake, one
synthetic structured task run as a job, usage recorded with `null` plus a
reason where unknown, tenant scoping.

Out (own slices): real adapters and anything that starts a CLI (F2-02),
skills registry and model routing (F2-03), memory and context building
(F2-04), rate cards and cost allocation (F2-05), the editing engine.

Nothing in this slice starts a provider process, reads a CLI's files or
tokens, or reaches the network. Claude Code with official OAuth stays the
chosen integration for tests in F2-02; this proposal does not reopen that.
**A green fake proves the platform's handling of each outcome, not anything
about a real provider's behaviour.**

## Interface

Python, in a new package `glowlabs.providers`. Names follow
`CONTRACTS_DRAFT.md` (`AIProvider`, `ProviderTask v1`).

```python
class AIProvider(Protocol):
    name: str                                   # stable identifier, e.g. "fake"

    def check_availability(self) -> Availability: ...
    def execute(self, task: ProviderTask, cancel: CancelSignal) -> ProviderResult: ...
```

`list_models`, `auth_guidance` and a separate `cancel_task` from the draft
contract are deliberately left for F2-02: the fake has no model catalogue to
verify and no authentication flow, and inventing them would be a claim about
providers. Cancellation is a signal passed into `execute`, because the
platform already cancels by terminating the handler's process tree.

### `Availability`

| Field | Type | Meaning |
| --- | --- | --- |
| `installed` | bool | the provider can be reached at all |
| `version` | str or null | as reported; null when unknown |
| `authenticated` | bool or null | null when it cannot be determined without executing |
| `capabilities` | list of str | e.g. `["structured_output"]` |
| `evidence` | str | how this was determined (never a secret) |

### `ProviderTask` v1

| Field | Type | Rule |
| --- | --- | --- |
| `schema_version` | `"provider_task.v1"` | |
| `organization_id` | UUID | from the job, never from the request body |
| `job_id`, `attempt` | UUID, int | correlation with the queue |
| `task_kind` | str | allow-listed; the first one is `structured_summary` |
| `input` | JSON object | validated against the task kind's input schema; data of this tenant only |
| `output_schema` | JSON Schema | the shape the result must have |
| `requested_model` | str or null | recorded as requested; not interpreted here |
| `deadline_seconds` | int | upper bound for `execute` |
| `principal_ref` | str | a non-secret reference to who runs it; never a token |

No free-form instructions select the operation: `task_kind` does.

### `ProviderResult`

| Field | Type | Rule |
| --- | --- | --- |
| `output` | JSON value | **untrusted** until validated against `output_schema` by the platform |
| `reported_model` | str or null | what the provider said it used; stored separately from `requested_model` |
| `usage` | `ProviderUsage` | see below |

### `ProviderUsage`: unknown is `null` with a reason

| Field | Type |
| --- | --- |
| `input_tokens`, `output_tokens` | int or null |
| `tokens_null_reason` | str or null: required when either token count is null |
| `cost_amount`, `cost_currency`, `cost_kind` | decimal string / ISO code / `actual`, `estimated`, `allocated`, or all null |
| `cost_null_reason` | str or null: required when `cost_amount` is null |
| `usage_source` | str: who reported it, e.g. `provider_reported`, `not_reported` |

This maps onto the existing `usage_events` columns (`provider`, `model`,
`input_tokens`, `output_tokens`, `tokens_null_reason`, `cost_*`,
`cost_null_reason`, `usage_source`) and their check constraints, which
already refuse a missing value without a reason. No zero is ever written for
an unknown. Proposed reason identifiers: `provider_did_not_report`,
`not_applicable_subscription`, `attempt_did_not_complete`.

### Typed errors

All derive from `ProviderError(code, retryable, detail)`; `detail` never
contains task input or output.

| Error | `code` | Retryable | Job outcome |
| --- | --- | --- | --- |
| `ProviderAuthRequired` | `auth_required` | no | `failed`; the operator must sign in to the provider |
| `ProviderRateLimited` | `rate_limited` | yes, after `retry_after_seconds` when given | `retry_wait`, bounded by `max_attempts` |
| `ProviderTimeout` | `provider_timeout` | yes | `retry_wait`, bounded |
| `ProviderMalformedOutput` | `invalid_output` | no | `failed`; the raw output is not stored as a result |
| `ProviderUnavailable` | `provider_unavailable` | yes | `retry_wait`, bounded |
| `ProviderCancelled` | `cancelled` | no | `cancelled` |

Output that parses but does not match `output_schema` is the platform's
finding, raised as `invalid_output` too: the handler validates, the provider
is not trusted to.

## The fake

`FakeProvider(script)`, deterministic, no clock, no randomness, no I/O. The
script maps a marker in the task input (`input.fake_behavior`) to a
behaviour, so one job request selects one case and the same request always
gives the same outcome:

| `fake_behavior` | Behaviour |
| --- | --- |
| `ok` | returns an output valid for the schema, derived from the input by a pure function; usage fully reported |
| `ok_usage_unavailable` | same output; token counts and cost null with `provider_did_not_report` |
| `invalid_json` | returns text that is not JSON |
| `schema_mismatch` | returns JSON that violates `output_schema` |
| `timeout` | blocks until the deadline or the cancel signal, then raises `ProviderTimeout` |
| `auth_required` | raises `ProviderAuthRequired` |
| `rate_limited` | raises `ProviderRateLimited(retry_after_seconds=N)` for the first K attempts, then behaves as `ok` |
| `hang_until_cancelled` | blocks until the cancel signal, then raises `ProviderCancelled` |

The fake is selected by configuration (`GLOWLABS_AI_PROVIDER=fake`, the only
accepted value in this slice) and is the only provider that exists. It is a
test and development device; it must be impossible to mistake its output for
a real model's: `reported_model` is `fake-deterministic-1` and every result
carries `"synthetic": true`.

## The one synthetic task

Job kind `structured_summary` (new value next to `brand_snapshot`), schema
version `structured_summary.v1`. Input: a brand of the caller's organization
and a `fake_behavior`. Output schema: `{title: string (1..80), points: array
of 1..5 strings, synthetic: true}`. The handler child process builds the
`ProviderTask`, calls the provider, validates the output, and reports result
and usage through the existing handler protocol (JSON lines on stdout),
extended with a `usage` message. The handler still has no database access;
the worker writes result and usage in one transaction as today.

Budgets: this slice reserves nothing. Connecting metered execution
(`run_metered`) to providers is F2-02/F2-05, where prices exist.

## Acceptance cases

Each is one job submitted through the API as tenant A unless stated; "usage"
means the `usage_events` row of the attempt. Fixtures name the exact inputs
and expected values.

| # | Case | Expected |
| --- | --- | --- |
| 1 | `ok` | job `succeeded`; result equals the fixture exactly; result validates against the schema; usage has provider `fake`, model `fake-deterministic-1`, token counts as in the fixture, no null reasons for tokens |
| 2 | `ok` twice | identical result hash both times |
| 3 | `ok_usage_unavailable` | job `succeeded`; `input_tokens`, `output_tokens`, `cost_amount` are null; `tokens_null_reason` and `cost_null_reason` are `provider_did_not_report`; nothing is zero |
| 4 | `invalid_json` | job `failed` with `invalid_output`, not retried; no `job_results` row; usage row exists with tokens null and reason `attempt_did_not_complete` |
| 5 | `schema_mismatch` | as 4; the mismatching output is not stored anywhere |
| 6 | `timeout` | attempt ends with `provider_timeout`; job goes to `retry_wait` and, after `max_attempts`, to `dead_letter`; one usage row per attempt |
| 7 | `auth_required` | job `failed` with `auth_required` after one attempt; no retry; the error says nothing about credentials beyond the code |
| 8 | `rate_limited` then success | first K attempts end in `retry_wait` with `rate_limited`; attempt K+1 succeeds; retry delay is at least `retry_after_seconds`; attempts never exceed `max_attempts` |
| 9 | cancellation | job on `hang_until_cancelled` is cancelled through the API; job `cancelled`; the handler process tree is gone; usage row with duration and tokens null with a reason |
| 10 | tenant scope | tenant B cannot read A's job, result or usage (404); a job of B naming A's brand is refused; the `ProviderTask` built for A contains no row of B (asserted on the task object) |
| 11 | no external effects | with the network unreachable and no provider CLI on `PATH` the whole suite passes; the fake opens no socket and starts no process (asserted by patching `socket.socket` and `subprocess.Popen` to fail) |
| 12 | secrets | no environment variable of GlowLabs or of any provider is passed to the fake; nothing under a user profile is read (asserted by patching `open` for paths outside the test directory) |
| 13 | contract | the OpenAPI contract and generated web types are regenerated; a job of the new kind is shown by the existing job page (result JSON, usage with unknown values labelled as unknown) in English and Spanish |

## Open questions for review

1. May the offline part start before F1-07 closes? (Phase gate.)
2. Is extending the handler protocol with a `usage` message acceptable, or
   should usage be part of the `result` message?
3. Should a `provider_unavailable` case be in this slice's fake? It is in the
   error table but has no acceptance case yet.
4. Usage for an attempt that failed: proposed as a row with nulls and a
   reason (consistent with abandoned attempts today). Confirm.
