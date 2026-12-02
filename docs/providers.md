# AI providers: the offline slice (F2-01)

Status: **implemented, awaiting review.** One provider exists: a built-in,
deterministic **fake**. It calls nothing, reads no credential, costs nothing,
and returns synthetic output. Claude Code and Codex are **not** invoked as
application providers; that is F2-02 and has its own gates (F0-08, VS-01).

The owner allowed this slice to proceed on 2026-12-02 while VS-01 is open,
as a narrow exception for synthetic inputs and the fake provider (ADR-026).

**A green fake shows how the platform handles each outcome. It says nothing
about any real provider.**

Specification: [proposal](proposals/f2-01-ai-provider.md) and
[fixtures](proposals/f2-01-fixtures.json). This page describes what was
built and where it differs.

## What exists

| Piece | Where |
| --- | --- |
| Provider contract: `AIProvider`, `ProviderTask` v1, `ProviderResult`, `ProviderUsage`, typed errors | `glowlabs/providers/base.py` |
| Deterministic fake | `glowlabs/providers/fake.py` |
| Job kind `structured_summary` (`structured_summary.v1`): schema, checker, the fake's pure output function | `glowlabs/domain/summary.py` |
| Handler: one provider call per attempt | `glowlabs/worker/summary_handler.py` |
| Job input, second kind, requested model | migration `0012` |
| Setting | `GLOWLABS_AI_PROVIDER`: unset (default) or `fake` |

## Switching it on

Unset by default: a `structured_summary` submission is refused with
`409 provider_not_configured` and nothing is queued. Everything else behaves
as before.

`scripts\demo.ps1` and `scripts\e2e.ps1` switch the fake on for their own
disposable stacks. To switch it on for the application, set
`GLOWLABS_AI_PROVIDER=fake` in `.env` (the owner's decision; there is no
reason to do so outside a demo).

## Submitting a job

`POST /api/v1/orgs/{org}/jobs` with `kind: "structured_summary"`,
`brand_id` and `input`:

| `input` field | Type | Default |
| --- | --- | --- |
| `fake_behavior` | `ok`, `ok_usage_unavailable`, `invalid_json`, `schema_mismatch`, `timeout`, `auth_required`, `rate_limited`, `unavailable`, `hang` | required |
| `fake_fail_attempts` | 0 to 9 | 0 |
| `fake_retry_after_seconds` | 0 to 600 | 0 |
| `fake_report_model` | boolean | true |
| `requested_model` | 1 to 120 characters, or null | null |
| `deadline_seconds` | 1 to 60 | 5 |

The `fake_*` fields are **simulated-outcome controls for tests and demos**.
They are part of this input only, the input is accepted only while the
configured provider is `fake`, and only `FakeProvider` reads them. A real
provider (F2-02) must not accept them.

There is no button for this kind in the web application. The job page shows
any job: result (with a "synthetic" notice), timeline and usage.

Permissions: the same roles as a snapshot job (`job:submit`: owner, admin,
editor). **This holds for the offline slice only.** Who may spend through a
real provider, and under which limits, is open and belongs to F2-02/F2-05.
No budget is reserved by this kind.

## Models: requested and reported

Two separate optional fields, never merged:

| | Stored | Shown |
| --- | --- | --- |
| requested | `jobs.input.requested_model`, `usage_events.requested_model` | "Requested model", or "Not specified" |
| reported | `usage_events.model` | "Reported model", or "Not reported" |

A difference between them is recorded and shown as it is. No warning is
raised for a mismatch: that is deferred until model routing exists (F2-03).
The fake does not honour the requested name; it always reports
`fake-deterministic-1`, or nothing when `fake_report_model` is false.

## Usage

One row per attempt in the existing ledger. Unknown is `null` with a
reason, never zero.

| Situation | Tokens | Cost | Source |
| --- | --- | --- | --- |
| provider answered and reported usage | 42 / 17 (constants of the fake) | null, `not_applicable_subscription` | `provider_reported` |
| provider answered without usage | null, `provider_did_not_report` | null, `provider_did_not_report` | `not_reported` |
| provider raised, timed out, or the process was stopped before it answered | null, `attempt_did_not_complete` | null, `attempt_did_not_complete` | `worker_measured` |
| worker died (recovered by the queue) | null, `unknown_attempt_abandoned` | same | `queue_recovery` (unchanged) |

If the provider answered and the attempt was then cancelled, the usage it
reported is kept: that call happened. Snapshot jobs record exactly what they
recorded before.

## Retries and a provider's minimum wait

Resolves the review note of 2026-12-01.

- Local backoff: `base × 2^(attempt−1)`, capped at 300 s (unchanged).
- A provider may state a minimum wait (`retry_after_seconds`). **It is never
  shortened**, by the cap or anything else: the delay is the larger of the
  two. A job waiting 600 s is not claimable before those 600 s.
- If the minimum is longer than 3600 s, or cannot be read, the retry
  sequence **ends**: the job fails with the provider's error code,
  `retryable: false` and `retry_terminated` (`retry_after_exceeds_limit` or
  `retry_after_invalid`). The platform does not call early and does not hold
  a job for hours.
- The value is checked before any conversion. A JSON integer of any size is
  only compared, never turned into a float: above 10^9 it is carried as
  `retry_after_too_large` (no number) and ends the sequence as
  `retry_after_exceeds_limit`. Negative, non-numeric and non-finite values
  end it as `retry_after_invalid`.
- `max_attempts` still bounds everything.

Code: `retry_plan` in `glowlabs/worker/main.py`. Tests:
`tests/backend/test_provider_retry.py`.

## Outcomes

| Provider outcome | Error code | Job |
| --- | --- | --- |
| sign-in needed | `auth_required` | failed, not retried |
| rate limited | `rate_limited` | retried as above |
| no answer before the deadline | `provider_timeout` | retried, then `dead_letter` |
| unavailable | `provider_unavailable` | retried, then `dead_letter` |
| output not JSON, or not matching the schema | `invalid_output` | failed; the output is discarded and stored nowhere |
| cancelled by a user | — | cancelled (the process tree is killed) |
| attempt longer than `GLOWLABS_JOB_ATTEMPT_TIMEOUT_SECONDS` | `attempt_timeout` | retried (the existing backstop) |

### Simulated failures say so

The first five codes above describe the provider's answer. They are stored
with the provider's name (`error.provider`), and the job page uses it:

- provider `fake`: the page says the failure is **simulated**, produced on
  purpose by the built-in fake, and that nobody has to do anything (no real
  provider was called, nobody was signed out). Reported by the owner on
  2026-12-02: "The AI provider needs to be signed in again" on a fake job
  read as an instruction to log in.
- any other provider: the actionable message is shown unchanged ("The AI
  provider needs to be signed in again."). Nothing a real provider reports
  is ever labelled simulated.

Errors that are not the provider's answer (`invalid_result`,
`attempt_timeout`, `provider_not_configured`) carry no provider name and
are shown as before.

## A second provider kind: `evidence_brief`

The offline Evidence → Brief slice uses the same provider contract, handler
protocol, retries and usage ledger with its own versioned result contract.
See [briefs.md](briefs.md).

## Differences from the proposal

- Retry delay: the proposal capped `max(backoff, retry_after)` at 300 s.
  Implemented as above (never shorter than the provider's minimum).
- The stored result is the output object itself (`title`, `points`,
  `synthetic`), with the schema version in `job_results.schema_version`.
- A handler `result` without a `usage` line is rejected (`invalid_result`).
- `brand_snapshot` accepts no `input` (absent or `{}`).
- Still not built, as proposed: `list_models`, `auth_guidance`,
  `cancel_task`; any real adapter.

## Migration 0012

Additive: `jobs.kind` may be `structured_summary`; `jobs.input` (JSON
object, at most 8 KiB, `{}` for existing jobs); `usage_events.requested_model`
(null for existing rows).

Downgrade to `0011` is refused, changing nothing, while a job of the new
kind, a non-empty input or a requested model exists. The way back is a
backup taken before the upgrade.

**The application databases are at `0008`.** Upgrading them is the owner's
decision and follows [upgrade-0011.md](upgrade-0011.md), which now ends at
`0012`. Nothing in this session migrated them.

## What stays open

- Real providers, their sign-in, permissions and spending controls (F2-02,
  F0-08, F2-05).
- Model routing and mismatch warnings (F2-03).
- A real provider writing a brief. The offline version exists:
  [briefs.md](briefs.md).
