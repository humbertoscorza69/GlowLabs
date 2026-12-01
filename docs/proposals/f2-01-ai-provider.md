# F2-01 proposal — AI provider interface and deterministic fake

Status: **implemented offline in session 2026-12-02-01, awaiting review**,
under a narrow owner exception for synthetic inputs and the fake provider
(ADR-026). What was built, and where it differs from this text (the retry
rule above all), is in [docs/providers.md](../providers.md). The text below
is the version 2 proposal as reviewed, kept for reference. Version 1 (session 2026-12-01-04) and its review against the
code (session -05, gaps G1 to G13) are folded into this text; the gap
numbers are kept as cross-references. Fixtures:
[f2-01-fixtures.json](f2-01-fixtures.json). Decision record: ADR-025.

## Gate

`BACKLOG.md`: F2-01 depends on **F1-07** (VS-01 accepted; open: real Safari,
clean machine, reboot, owner decisions) and **F0-08** (AI plans and
execution principal; blocked on the owner). The slice below is offline and
needs nothing from F0-08, but it is phase 2 work. **It starts only when the
owner or the reviewer says the offline part may start before VS-01 closes.**

## Scope

In: one provider interface, typed errors, a deterministic fake, one
synthetic job kind, usage recorded with `null` plus a reason where unknown,
requested and reported model as two separate optional fields, tenant scope.

Out, each in its own slice: real adapters and anything that starts a CLI
(F2-02), skills and model routing (F2-03), memory and context (F2-04), rate
cards and allocation (F2-05), the editing engine.

Hard limits of this slice: no runtime provider other than the fake; Claude
Code and Codex are not invoked as application providers; no CLI credential
or token is read; no network, no paid call. Claude Code with official OAuth
stays the chosen integration for F2-02. **A green fake shows how the
platform handles each outcome. It says nothing about any real provider.**

## Contracts today (verified at `4be1b2b`) and what changes

| Area | Today | Change |
| --- | --- | --- |
| Job kinds | `jobs.kind CHECK (kind IN ('brand_snapshot'))`; `JOB_KINDS`, `JobCreate.kind`, `JobOut.kind` the same literal (G1) | add `structured_summary` everywhere |
| Job input | none: a job has `brand_id` and `request_hash` (G2) | `jobs.input jsonb NOT NULL DEFAULT '{}'`, validated per kind, at most 8 KiB, part of `request_hash` |
| Result validation | `Worker._validate_result` checks snapshot keys for every job (G3) | one validator per kind |
| Usage per attempt | one `usage_events` row, `kind = 'job_attempt'`, `UNIQUE (job_id, attempt, kind)`; `_record_usage` writes `usage_source = 'worker_measured'`, `tokens_null_reason = 'no_ai_invocation'`, `cost_null_reason = 'local_compute_not_metered'` and no provider, model, tokens or cost (G4, G5) | `Usage` carries the provider fields; **one provider call per attempt, folded into that row**; the snapshot kind writes exactly what it writes today |
| Models | one column `usage_events.model` (G6) | `model` is the **reported** model; new nullable `requested_model` |
| Handler protocol | JSON lines `progress`, `result`, `error {code, retryable}` (G7) | optional `usage` line; optional `retry_after_seconds` on `error` |
| Retry delay | `job_retry_base_seconds * 2^(attempt-1)`, capped at 300 s (G8) | `max(backoff, retry_after_seconds)`, same cap |
| Timeouts | worker kills the process tree at `job_attempt_timeout_seconds`, error `attempt_timeout` (G9) | provider deadline is inside the handler and must be shorter; `attempt_timeout` stays the backstop |
| Cancellation | API sets `cancel_requested`; the worker kills the process tree and writes `cancelled` with a usage row; a persisted cancellation wins over any failure (G10) | unchanged; the provider is never asked to cancel |
| Handler environment | every `GLOWLABS_*` variable removed; no database access (G11) | unchanged; the provider name travels in the task document |
| Attempts | each attempt is a new process (G12) | fake behaviour depends on `attempt`, never on memory |
| Failure outcomes | not retryable: `failed`; retryable with attempts left: `retry_wait`; exhausted: `dead_letter`, keeping the last attempt's error | unchanged |
| Web labels | `reasons.*`, `errors.*`, `kinds.*` in English and Spanish (G13) | new identifiers get both languages |

## Interface (`glowlabs.providers`, new package)

```python
class AIProvider(Protocol):
    name: str                                   # "fake" in this slice

    def check_availability(self) -> Availability: ...
    def execute(self, task: ProviderTask) -> ProviderResult: ...
```

`list_models`, `auth_guidance` and `cancel_task` from `CONTRACTS_DRAFT.md`
are left to F2-02: the fake has no catalogue and no sign-in, and the
platform cancels by ending the handler process, not by asking the provider.
`execute` is synchronous and is bounded by `task.deadline_seconds`.

`Availability`: `installed: bool`, `version: str | None`,
`authenticated: bool | None` (null: cannot be known without executing),
`capabilities: list[str]`, `evidence: str` (never a secret).

### `ProviderTask` v1

| Field | Type | Rule |
| --- | --- | --- |
| `schema_version` | `"provider_task.v1"` | |
| `organization_id` | UUID | from the claimed job, never from a request body |
| `job_id`, `attempt` | UUID, int | from the claim |
| `task_kind` | str | allow-listed; first one `structured_summary` |
| `input` | object | the job's validated input plus the brand row of this organization; nothing of another tenant |
| `output_schema` | JSON Schema | what the output must match |
| `requested_model` | str or null | optional; see "Models" |
| `deadline_seconds` | int | shorter than the attempt timeout |
| `principal_ref` | str | non-secret label of who runs it (`"fake"`); never a token |

### `ProviderResult`

`output` (any JSON, **untrusted** until the handler validates it against
`output_schema`), `reported_model: str | None`, `usage: ProviderUsage`.

### `ProviderUsage`

| Field | Type |
| --- | --- |
| `usage_source` | str: `provider_reported` or `not_reported` |
| `input_tokens`, `output_tokens` | int or null |
| `tokens_null_reason` | str or null; required when either count is null |
| `cost_amount`, `cost_currency`, `cost_kind` | all set or all null |
| `cost_null_reason` | str or null; required when `cost_amount` is null |

It maps one to one onto `usage_events` and satisfies its existing
constraints (`usage_tokens_known_or_reason`, `usage_cost_known_or_reason`).
A zero is only ever written when a provider reported zero.

Reason identifiers introduced: `provider_did_not_report`,
`not_applicable_subscription`, `attempt_did_not_complete`.

### Models: requested and reported are separate, both optional

| | Stored in | Null means |
| --- | --- | --- |
| requested | `jobs.input.requested_model` (what was asked) and `usage_events.requested_model` (per attempt) | the caller expressed no preference |
| reported | `usage_events.model` | the provider did not say what it used, or the attempt did not complete |

Rules: neither is derived from the other; a difference between them is
normal and is recorded, never corrected; neither has a "reason" column (a
null model is not a measurement that failed, it is information nobody
gave). No routing happens in this slice: `requested_model` is recorded and
passed through, not interpreted.

Fake behaviour:

| `requested_model` | `fake_report_model` (input, default `true`) | Fake does | Recorded |
| --- | --- | --- | --- |
| absent or null | true | runs normally | requested null, reported `fake-deterministic-1` |
| `"anything"` | true | runs normally; it does not check or honour the name | requested `"anything"`, reported `fake-deterministic-1` (they differ: expected) |
| absent or null | false | runs normally | both null |
| `"anything"` | false | runs normally | requested `"anything"`, reported null |
| any | any, and the provider raised an error or the process was killed (timeout, cancellation) | — | requested as given, reported null |
| any | true, and the provider answered but its output was rejected (`invalid_json`, `schema_mismatch`) | answered | requested as given, reported `fake-deterministic-1`: the provider did report it |

`requested_model` is a free string of 1 to 120 characters in this slice
(there is no catalogue to validate against yet).

### Typed errors

`ProviderError(code, retryable, detail)`; `detail` never contains task input
or output.

| Error | `code` | Retryable | Handler line | Job |
| --- | --- | --- | --- | --- |
| `ProviderAuthRequired` | `auth_required` | no | `error` | `failed` |
| `ProviderRateLimited` | `rate_limited` | yes | `error` with `retry_after_seconds` | `retry_wait` then as attempts allow |
| `ProviderTimeout` | `provider_timeout` | yes | `error` | `retry_wait`, finally `dead_letter` |
| `ProviderUnavailable` | `provider_unavailable` | yes | `error` | `retry_wait`, finally `dead_letter` |
| `ProviderMalformedOutput` | `invalid_output` | no | `error` | `failed`; output not stored |

Output that parses but does not match `output_schema` is found by the
handler and reported as `invalid_output` as well. There is no
`ProviderCancelled`: a cancelled attempt is a killed process (G10).

## The fake

`FakeProvider`: no clock except the deadline wait, no randomness, no file,
no socket, no child process. Its behaviour is a pure function of
`task.input` and `task.attempt`.

| `input.fake_behavior` | Behaviour |
| --- | --- |
| `ok` | output derived from the brand by a pure function; usage reported with the constant token counts 42 and 17 (**constants of the fake, not a count of anything**); cost null, reason `not_applicable_subscription` |
| `ok_usage_unavailable` | same output; tokens and cost null, reason `provider_did_not_report`, `usage_source = not_reported` |
| `invalid_json` | returns text that is not JSON |
| `schema_mismatch` | returns JSON that violates the schema |
| `timeout` | waits `deadline_seconds`, raises `ProviderTimeout` |
| `auth_required` | raises `ProviderAuthRequired` |
| `rate_limited` | raises `ProviderRateLimited(retry_after_seconds = input.fake_retry_after_seconds)` while `attempt <= input.fake_fail_attempts`; afterwards behaves as `ok` |
| `unavailable` | raises `ProviderUnavailable` on every attempt |
| `hang` | waits until the process is killed (used for cancellation and for the attempt-timeout backstop) |

Every successful output carries `"synthetic": true`.

Selection: setting `GLOWLABS_AI_PROVIDER`, accepted values: unset or `fake`.
The **worker** reads it and writes `"provider": "fake"` into the task
document it sends to the handler (G11). With the setting unset, submitting a
`structured_summary` job is refused by the API with `409
provider_not_configured`; nothing is queued. The setting is unset by
default, so an installation that does nothing behaves exactly as today.

## The synthetic job kind

`structured_summary`, schema version `structured_summary.v1`.

Request: `POST /orgs/{org}/jobs` with `kind`, `brand_id` and `input`:

| `input` field | Type | Default |
| --- | --- | --- |
| `fake_behavior` | one of the nine values above | required |
| `fake_fail_attempts` | int 0 to 9 | 0 |
| `fake_retry_after_seconds` | int 0 to 600 | 0 |
| `fake_report_model` | bool | true |
| `requested_model` | string 1 to 120, or null | null |
| `deadline_seconds` | int 1 to 60 | 5 |

Unknown fields are rejected, as everywhere. For `brand_snapshot`, `input`
must be absent or `{}`. The `fake_*` fields exist because the only provider
is the fake; they are refused when another provider is selected (F2-02).

Output schema: `{title: string 1..80, points: 1..5 strings of 1..200,
synthetic: true}`, no other properties.

The handler builds the `ProviderTask`, calls the provider, validates the
output, and emits `usage` then `result`, or `usage` (when known) then
`error`. It still has no database access. The worker writes result and usage
in one transaction, as today. When no `usage` line arrived (killed, crashed,
timed out outside), the worker writes the row itself: provider name from the
task, requested model from the job input, reported model null, tokens and
cost null with reason `attempt_did_not_complete`.

Permissions: `job:submit`, `job:read`, `job:cancel` as today. No budget is
reserved (metered execution is F2-02/F2-05). No new page: the existing job
page shows any kind; it gains labels only.

## Implementation sequence

Six steps, each mergeable and green on its own. S1 to S3 touch no provider
code and change no behaviour of the existing kind.

### S1 — schema and job input

- Migration `0012` (next free number at the time), additive:
  widen the `jobs.kind` check to the two kinds; `jobs.input jsonb NOT NULL
  DEFAULT '{}'` with `CHECK (jsonb_typeof(input) = 'object' AND
  octet_length(input::text) <= 8192)`; `usage_events.requested_model text`
  (nullable, length check 1..120). No data change: existing jobs get `{}`,
  existing usage rows get null.
- Downgrade (ADR-021): refused, changing nothing, while a job of the new
  kind, a non-empty `input` or a non-null `requested_model` exists; otherwise
  restores `0011` exactly.
- `queue.submit_job` takes `input`; `request_hash` covers it (canonical
  JSON), so the same idempotency key with a different input is
  `idempotency_key_reused`, as it is today for a different brand.
- API: `JobCreate.input`, per-kind validation; `JobOut.input`;
  `provider_not_configured`. Contract and generated types regenerated.
- Depends on: nothing. Application databases: another migration to apply
  after `0011`, with the same backup-first procedure.
- Tests: migration from `0011` with jobs and usage rows (rows unchanged,
  defaults applied) and from empty; downgrade refused / allowed; input
  validation per kind (unknown field, oversize, wrong type, input on a
  snapshot job); idempotent replay with same and different input; tenant B
  cannot submit for A's brand or read A's job input; snapshot suite
  unchanged.

### S2 — usage contract

- `queue.Usage` gains `provider`, `requested_model`, `model`,
  `usage_source`, `input_tokens`, `output_tokens`, `tokens_null_reason`,
  `cost_amount`, `cost_currency`, `cost_kind`, `cost_null_reason`, with
  defaults that reproduce today's row for the snapshot kind.
  `_record_usage` writes them. `UsageEventOut` gains `requested_model`.
- Depends on: S1 (column).
- Tests: snapshot usage rows byte-identical to before for every outcome
  (succeeded, failed, cancelled, abandoned); database constraints refuse a
  null without a reason through the new path too; API shows both model
  fields; tenant isolation of usage unchanged.

### S3 — handler protocol and worker

- `runner`: accepts at most one `usage` line per attempt (a second one is a
  protocol error: `invalid_result`); `error.retry_after_seconds` (number,
  0..3600) optional.
- `Worker`: validator chosen by job kind; retry delay
  `min(300, max(backoff, retry_after_seconds))`; provider name and job input
  put into the task document; worker-written usage when the handler sent
  none.
- Depends on: S2.
- Tests, with test handlers in `tests/backend/handlers` (no provider yet):
  usage line recorded; two usage lines rejected; malformed usage line
  rejected; retry delay honours `retry_after_seconds` and the cap; a killed
  handler gets the worker-written row; existing recovery, cancellation and
  timeout tests unchanged.

### S4 — provider package and fake

- `glowlabs.providers`: the protocol, dataclasses, errors, `FakeProvider`,
  `get_provider(name)` with exactly one entry.
- Depends on: nothing at runtime (pure Python); logically after S1 to S3.
- Tests, unit level: every behaviour in the table for attempts 1 to 4; the
  four model combinations; determinism (same task, same result, byte for
  byte); with `socket.socket`, `subprocess.Popen` and `open` patched to
  raise, every behaviour still works; the fake reads no environment
  variable.

### S5 — the job kind end to end

- `handler_main` dispatches on kind; `structured_summary` handler as
  described; `domain` module for the schema and the pure output function.
- Depends on: S1 to S4.
- Tests: acceptance cases 1 to 14 below, through the API with a real worker
  process, on portable PostgreSQL and on Docker Compose.

### S6 — contract, labels, documentation

- English and Spanish labels: `kinds.structured_summary`; reasons
  `provider_did_not_report`, `not_applicable_subscription`,
  `attempt_did_not_complete`; errors `auth_required`, `rate_limited`,
  `provider_timeout`, `provider_unavailable`, `invalid_output`,
  `provider_not_configured`. Usage panel shows "Requested model" and
  "Reported model", each "Not specified" / "Not reported" when null.
- `.env.example` (`GLOWLABS_AI_PROVIDER`, commented out), README, a
  `docs/providers.md`, upgrade notes for `0012`.
- Depends on: S5.
- Tests: catalog parity test; one browser journey per browser that opens a
  finished `structured_summary` job (submitted through the API) and reads
  the usage panel in both languages; contract drift check.

## Acceptance cases

One job submitted through the API as tenant A unless stated. "Usage" is the
`usage_events` row of the attempt. Exact inputs and expected values are in
the fixtures file; case ids match.

| # | Case | Expected |
| --- | --- | --- |
| 1 | `ok` | job `succeeded`; result equals the fixture; usage: provider `fake`, reported model `fake-deterministic-1`, requested model null, tokens 42 / 17, `tokens_null_reason` null, cost null with `not_applicable_subscription`, `usage_source` `provider_reported`, duration measured |
| 2 | `ok` twice (two idempotency keys) | identical `result_hash` |
| 3 | `ok_usage_unavailable` | `succeeded`; both token counts and cost null; both reasons `provider_did_not_report`; `usage_source` `not_reported`; no zero anywhere |
| 4 | `invalid_json` | `failed`, error `invalid_output`, one attempt, no `job_results` row; usage as the provider reported it for the call (tokens null, `provider_did_not_report`) |
| 5 | `schema_mismatch` | as 4; the rejected output is in no table, audit event or log |
| 6 | `timeout`, `deadline_seconds` 1, `max_attempts` 3 | attempts 1 and 2 end `retry_wait` with `provider_timeout`; attempt 3 ends `dead_letter` whose error is still `provider_timeout`; three usage rows, tokens null with `attempt_did_not_complete` |
| 7 | `auth_required` | `failed` after one attempt, error `auth_required`; error text contains no credential-related detail beyond the code |
| 8 | `rate_limited`, fail 2 attempts, retry after 1 s | attempts 1 and 2 `retry_wait` with `rate_limited` and a scheduled delay of at least 1 s; attempt 3 `succeeded`; three usage rows |
| 9 | `rate_limited`, fail 9 attempts | never more than `max_attempts` attempts; ends `dead_letter` with `rate_limited` |
| 10 | `unavailable` | `retry_wait` then `dead_letter` with `provider_unavailable` |
| 11 | cancellation: `hang`, then `POST .../cancel` while running | job `cancelled`; handler process tree gone; usage row outcome `cancelled`, duration measured, reported model null, tokens null with `attempt_did_not_complete`; a failure racing the cancellation still ends `cancelled` |
| 12 | attempt-timeout backstop: `hang` with a short `job_attempt_timeout_seconds` | attempt ends with `attempt_timeout` (the existing code), usage written by the worker |
| 13 | models | the five rows of the model table: requested and reported stored independently; requested also visible in `JobOut.input` |
| 14 | tenant scope | tenant B gets 404 for A's job, input, result, events and usage; B cannot submit for A's brand; the task document built for A's job contains A's organization id and brand only (asserted on the document a test handler receives) |
| 15 | provider not configured | with `GLOWLABS_AI_PROVIDER` unset the submission is `409 provider_not_configured` and no job row exists; `brand_snapshot` still works |
| 16 | no external effects, no secrets | S4's patched-I/O tests; and the whole suite passes with no provider CLI on `PATH`; the handler's environment still has no `GLOWLABS_*` variable |
| 17 | contract and labels | S6's tests |

## Decisions still needed

Product (owner):

1. **Gate**: may this offline slice start while VS-01 is open?
2. **Model mismatch**: when the reported model differs from the requested
   one, is recording both enough, or should the job page flag it? Proposed:
   record and show both, no flag, until routing exists (F2-03).
3. **Who may submit provider jobs**: proposed the same roles as snapshot
   jobs (owner, admin, editor). Real providers cost money; confirm before
   F2-02, not needed for the fake.

Technical (reviewer):

4. `jobs.input` as a general column (proposed) or a table per kind.
5. One provider call per attempt for the first slice (proposed), which
   keeps one usage row per attempt.
6. A provider asking for a retry delay above the 300 s cap: proposed, wait
   the cap and let `max_attempts` bound it; alternative, fail at once.
7. `fake_*` fields in the public job contract (proposed, clearly named and
   refused for other providers) or a separate test-only endpoint.
8. Usage for a failed provider call: one row with nulls and a reason
   (proposed; consistent with abandoned attempts today).
