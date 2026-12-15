# Backlog ejecutable

## Review fixes, link hardening, pilot preparation — 2026-12-15, session 02 (Claude Code): REVIEW, awaiting independent review

Evidence: [docs/sessions/2026-12-15-02.md](docs/sessions/2026-12-15-02.md).
Runbook: [docs/pilot-runbook.md](docs/pilot-runbook.md). ADR-031.
Nothing is accepted. Never run against Meta. Public exposure and the application database upgrade remain pending. VS-01 remains open.

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| IG-07 review of `4353084`, `68ed317` | DONE by a separate reviewing agent, fixes in REVIEW | No critical or high finding. 13 medium and low findings: two deadlock paths, insights lost on a rate limit, stale attempt deleting a fresh token, resume without progress on a small limit, inflated counters, truncated pages, double insert, state burnt by another browser, weak tests, document drift. 12 fixed with a test each; 1 (media deleted at Instagram stays stored) documented, not built | Review by Codex or the owner; the reviewer and the author were agents of the same session |
| IG-08 rate limits on public link endpoints | REVIEW (mock only) | Per address and per endpoint in memory, per link in the database, 429 with `Retry-After`, callback redirects; trusted proxy hops setting; web proxy forwards the address and `Retry-After`; client pages show the wait | Limits measured from outside once an HTTPS address exists; a real 429 through the real proxy to a browser is not tested end to end; limiter is per process |
| IG-09 agency approval before replacement | REVIEW (mock only) | First connection and same-account renewal immediate; another account waits as a pending replacement until a member approves or rejects; expiry, supersede, concurrency, cross-tenant; brand-page panel and client messages in EN and ES. Migration `0017` | Owner confirmed 2026-12-15: same-account renewal needs no approval. Independent review |
| IG-10 pilot tooling | REVIEW (rehearsed on the stand-in) | `scripts\pilot_db.ps1` (disposable `glowlabs_pilot` at `0017`), `scripts\pilot.ps1` (loopback stack, mock or live), `scripts\pilot_smoke.py` (first smoke test and report); runbook with the callback, the Unified Login configuration and what to record | Live mode never started. HTTPS termination not set up |
| IG-03 first live read | BLOCKED, owner | Now a runbook phase with a smoke test | Meta configuration; HTTPS origin resolving on the server; live settings typed by the owner |
| IG-11 real client link | PENDING, owner decision | Requirements listed in the runbook, "Before a real client link" | Public exposure; live mode and advanced access or tester role; deletion callbacks and privacy text; where pilot data lives |
| F1-02 | REVIEW | Schema head is now `0017` | Owner authorization; application databases are at `0008` |
| WP-4, WP-5 | PREPARED, not started | Unchanged, kept as separate packages | As before |

Checks: backend **931 passed**; web typecheck clean, **76** unit tests;
contract up to date; **128** browser tests (Edge and Chrome) on the isolated
stack; pilot and Reel tests **31**; whole demo passed, nine link and import
steps; pilot rehearsal on the stand-in, six smoke steps PASS.
NOT RUN: anything against Meta; live mode of the pilot stack; HTTPS; a real
429 end to end; Docker Compose; Safari; clean machine; second machine;
reboot; application database upgrade; linter (`ruff` not installed).

## Client connection link, history import, Reel analysis demo — 2026-12-15, session 01 (Claude Code): REVIEW, awaiting independent review

Evidence and demo path: [docs/sessions/2026-12-15-01.md](docs/sessions/2026-12-15-01.md).
Description and live-pilot requirements: [docs/instagram.md](docs/instagram.md). ADR-030.
Next packages: [docs/proposals/work-packages-2026-12-15.md](docs/proposals/work-packages-2026-12-15.md).
Nothing is accepted. Never run against Meta or Apify. VS-01 remains open; its items are unchanged.

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| IG-05 client connection link | REVIEW (mock only) | "Generate client connection link" (EN, ES). Link expires, can be revoked, is single-use, bound to organization and brand; secret in the address fragment, stored as a digest. Fresh single-use state per authorization, bound to the link and the browser. Client pages `/connect`, `/connect/result` without login. Tested with two browser contexts: success, denial, expired link and state, replay, other browser, revoked, cross-tenant, role. Migration `0016` | Independent review. Request-rate limit on the public endpoints before any exposure. Live test (IG-03, IG-04) |
| IG-06 history import | REVIEW (mock only) | "Import history": job kind `instagram_history`, pages stored as they arrive with a checkpoint, one row per media id, per-run item limit, rate limit, cancel, resume, revoked access. Page shows progress, oldest date, counts, coverage gaps, unavailable metrics with reasons. Proven on 137 media (more than 25), paused at 50 and resumed, interrupted and resumed. Quick sync kept; it now updates in place | Independent review. Rate-limit headers not read. No call budget. Behaviour of `until`, `limit` and old media at Meta unverified |
| RA-01 Reel analysis demo | REVIEW (local, synthetic) | `scripts\demo_reels.ps1`: six synthetic Reels generated locally; evidence from the files only (scenes, frames, on-screen text by Windows OCR, transcript by the Windows es-ES recognizer, all with timestamps); rule-based observations on hook, structure, script and CTA; comparison on a stated metric and window; one idea, recording brief and CTA, each tied to evidence | Independent review. No real footage, no language model. The supplied editing skills and Vedit were not used (licence not cleared). Partner's editing skill review still first for any editing engine |
| WP-4 competitor benchmarking (Apify) | PREPARED, not started | Actors, input and output fields, prices, spend cap parameters, terms and retention verified on Apify's pages; limits proposed (about $0.41 expected, cap $0.75 per run) | Owner decision on Instagram's terms and personal data (ADR); Apify account and token entered by the owner; one capped live run to confirm fields |
| WP-5 Meta Ads reporting (read-only) | PREPARED, not started | `ads_read` only, in a second login configuration; endpoints, fields, attribution windows, rate limits, paid/organic link and known gaps verified on Meta's pages; two official pages disagree on attribution windows | Second configuration shown possible in the dashboard; advanced access and business verification; one live read to settle account listing and windows |
| IG-03 first live read | BLOCKED, owner | A client link additionally needs GlowLabs reachable over HTTPS from the client's network (docs/instagram.md, "Requirements for a live pilot") | As before, plus: application database needs `0016`; client outside the app's roles needs live mode and advanced access |
| F1-02 | REVIEW | Schema head is now `0016` | Owner authorization; application databases are at `0008` |
| F1-07 | BLOCKED (partial) | Nothing new | Real Safari, clean machine, second machine, reboot: NOT RUN |

Checks: backend **866 passed**; web typecheck clean, **66** unit tests;
contract regenerated; **120** browser tests (Edge and Chrome) on the isolated
stack with the Meta stand-in; migration `0016` from `0015`, from an empty
database, and its downgrade policy; whole demo passed, including eight steps
of the link and import; Reel demo passed, **16** tests.
NOT RUN: anything against Meta, Apify or any provider; Docker Compose;
Safari; clean machine; second machine; reboot; application database upgrade;
linter (`ruff` not installed).

## Read-only Instagram connection (Unified Login, mocked Meta) — 2026-12-14, session 01 (Claude Code): REVIEW, awaiting independent review

Evidence and demo path: [docs/sessions/2026-12-14-01.md](docs/sessions/2026-12-14-01.md).
Description, verified and unverified Meta facts, remaining setup: [docs/instagram.md](docs/instagram.md).
Next packages: [docs/proposals/work-packages-2026-12-14.md](docs/proposals/work-packages-2026-12-14.md).
Nothing is accepted. Never run against Meta. VS-01 remains open; its items are unchanged.

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| IG-01 read-only connection | REVIEW (mock only) | "Connect Instagram" on the brand page. Unified Login authorization, single-use state bound to member, organization and brand, callback, token encrypted (AES-256-GCM) and unreadable by the API's database role, account choice, status, local disconnect. Permissions `instagram:read`, `instagram:sync`, `instagram:connect`. Migration `0015`. ADR-029 | Independent review. Live test (IG-03) |
| IG-02 read-only sync | REVIEW (mock only) | Job kind `instagram_sync`, contract `instagram_sync.v1`: profile and 25 most recent posts; each metric is a value or `null` with a reason, never zero. A rejected token fails once, deletes the token, asks to authorize again. `scripts\demo_instagram.py` in `scripts\demo.ps1` | Independent review. Stories, account insights, history, scheduled sync: not built |
| IG-03 first live read | BLOCKED, owner | Exact callback path, minimum permissions and dashboard steps written in docs/instagram.md | (1) Meta app has no compatible Unified Login configuration ("No compatible configurations found"). (2) GlowLabs has no HTTPS address for `…/api/v1/meta/oauth/callback`; exposure is a separate authorization. (3) Tester role for the professional account. (4) Operator types app id, secret, configuration id and token key into `.env`. (5) Application database is at `0008`; needs `0015`. (6) Eight points Meta's pages did not settle, to observe in that test |
| IG-04 before accounts outside the app's roles | NOT STARTED | Nothing | Advanced access per permission (app review), business verification accepted, live mode, data-deletion and deauthorization callbacks, privacy policy text |
| WP-1 comments → inbox → lead/handoff | PREPARED, not started | Package written: reuse, verified Meta rules, committed and deduplicated send intents, uncertain delivery never resent, sending disabled | Owner authorization per slice; `instagram_manage_comments`; webhooks need HTTPS, live mode, advanced access |
| WP-2 publishing | PREPARED, not started | Job defined from approved video version to verified publication; never repeats `media_publish` blindly | No video-version or approval entity yet; `instagram_content_publish`; owner go-ahead for a live write |
| WP-3 research and editing | PREPARED, not run | `apify/instagram-reel-scraper` documented (fields, price, cost cap, terms), not run. Windows CPU test written, not run (nothing installed). Vedit `bffaf134` and the two supplied skills inventoried by reading; reusable pieces recorded | Owner decisions: Instagram's terms on automated collection; licence of the supplied skills ("not resellable"); authorization to install `faster-whisper`; partner's editing skill review still first |
| F1-02 | REVIEW | Schema head is now `0015` | Owner authorization; application databases are at `0008` |
| F1-07 | BLOCKED (partial) | Nothing new | Real Safari, clean machine, second machine, reboot: NOT RUN |

Checks: backend **818 passed**; web typecheck clean, **47** unit tests;
contract regenerated; **90** browser tests (Edge and Chrome) on the isolated
stack with the Meta stand-in; migration `0015` from `0014`, from an empty
database, and its downgrade policy; whole demo passed.
NOT RUN: anything against Meta, Apify, or any provider; the Windows CPU
transcript test; the editing comparison; Docker Compose; Safari; clean
machine; second machine; reboot; application database upgrade.

## Offline conversation workflow (comment → reply intent → lead → handoff) — 2026-12-05, session 01 (Claude Code): REVIEW, awaiting independent review

Evidence and demo path: [docs/sessions/2026-12-05-01.md](docs/sessions/2026-12-05-01.md).
Description, reuse table and Meta boundary: [docs/conversations.md](docs/conversations.md).
Nothing is accepted. VS-01 remains open; its items are unchanged.

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| CONV-01 (roadmap step 6, dry run) | REVIEW | Synthetic Instagram comment containing `price` → deterministic policy gate → one simulated reply intent (never sent) → one tenant-scoped lead → one open handoff. Job kind `conversation_flow`, contract `conversation_flow.v1`, migration `0014`, flow `price_inquiry.v1`, brand-page section and trace page, `scripts\demo_conversation.py`. Flow shape, keyword matcher, condition operators and traversal adapted from ZernFlow `e33ed46` (MIT, [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)); OpenReply `553bd17` read as reference only. ADR-028 | Independent review. Open: should a denied reply still create the lead and handoff; who may read conversations |
| CONV-02 direct Meta pilot | NOT STARTED, needs owner authorization | Boundary, settings and permissions to verify, and test list written down in docs/conversations.md | Depends on CONV-01 review and on verifying official Meta documentation. Acceptance: consent, webhook verification, deduplication and revocation tests pass on a test account, read-first, before any sending. The Meta app was not opened or changed |
| CONV-03 visual builder, CONV-04 CRM pipeline | NOT STARTED | Nothing | After CONV-01 is accepted |
| F1-02 | REVIEW | Schema head is now `0014` | Owner authorization; application databases are at `0008` |
| F1-07 | BLOCKED (partial) | Nothing new | Real Safari, clean machine, second machine, reboot: NOT RUN |

Checks: backend **746 passed**; web typecheck clean, **35** unit tests;
contract regenerated; **80** browser tests (Edge and Chrome) on the isolated
stack; migration `0014` from `0013`, from an empty database, and its
downgrade policy; whole demo: see the handoff.
NOT RUN: Docker Compose, Safari, clean machine, second machine, reboot,
application database upgrade, any check of Meta documentation or policy.

## Goal form regression, simulated failures, offline Evidence → Brief — 2026-12-02, session 03 (Claude Code): REVIEW, awaiting independent review

Evidence and demo path: [docs/sessions/2026-12-02-03.md](docs/sessions/2026-12-02-03.md).
Answers the block "Owner walkthrough — updated demo" below. Nothing is
accepted. VS-01 remains open; its items are unchanged.

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| F1-03 | FIXED, review pending | Reach with Money reproduced (the server accepted any unit for Reach; Revenue → Reach kept Money; pending or failed rules offered every unit). Count metrics now take Number only, on the server and in the form; Revenue → Reach clears unit and currency on screen and in the request, in create and edit; with rules pending or failed the form explains and cannot be sent. [docs/goals.md](docs/goals.md), ADR-027 | Owner acceptance of the reported case. Open: should a count metric also take Percent? No database constraint for the new rule |
| F2-01 | FIXED, review pending | A fake provider's failure is shown as simulated, needing no action; a real provider's message stays actionable (`error.provider`). [docs/providers.md](docs/providers.md) | Review |
| F3 (preview, offline only) | REVIEW | Evidence → Brief: job kind `evidence_brief`, contract `evidence_brief.v1`, migration `0013`, request and reopen from the brand page, readable result. Synthetic evidence, fixed template, fake provider. [docs/briefs.md](docs/briefs.md), ADR-027 | Owner and partner feedback on hook, shots and CTA (questions in docs/briefs.md). Real provider, real evidence, review and approval of a brief: not started, in their phases |
| F2-02, F3-01, F3-02, F3-04 | unchanged | Nothing. No CLI, Apify, Meta, scheduling or editing work | Their gates and the ten decisions of the F3 proposal |
| F1-02 | REVIEW | Upgrade runbook now ends at `0013` | Owner authorization; application databases are at `0008` |
| F1-07 | BLOCKED (partial) | Nothing new | Real Safari, clean machine, second machine, reboot: NOT RUN |

Checks: backend **583 passed**; web typecheck clean, **27** unit tests;
contract regenerated; **76** browser tests (Edge and Chrome) on the isolated
stack next to the owner's demo; both demo scripts on an isolated stack
(13 steps, 5 provider jobs, 1 brief). Migration `0013` tested from `0012`
and from an empty database.
NOT RUN: `scriptsdemo.ps1` as a whole and anything on ports 3100/8100
(owner's demo), Docker Compose, Safari, clean machine, second machine,
reboot, application database upgrade.

Not addressed (Codex follow-up below): database-server ownership when both
E2E modes cold-start at the same time. Unchanged; parallel cold starts are
still not advertised.

## Owner walkthrough — updated demo

The owner inspected the synthetic provider jobs. The auth-required case
failed once as designed. The rate-limited scenario succeeded on attempt
three. Clarify in the demo error message that the sign-in failure is
simulated and requires no action from the user.

F1-03 follow-up: the owner screenshot shows Reach paired with Money and
a visible currency input. Reproduce in the running build, including an
initial rules request that is pending or unavailable and transitions from
Revenue to Reach. The form should offer Number for Reach and clear the
currency field. Acceptance remains pending for this case.

## Codex follow-up — 2026-12-02

At `b00fb40`, the retry parser guards large integers before float conversion
and E2E modes use distinct disposable database names. The owner's demo web
and API responded, including the database-backed health check.

Before advertising concurrent cold starts of both E2E modes on one engine,
address database-server ownership. If a run starts the shared server, its
cleanup can stop it while the other run still needs it. Require a prestarted
server for parallel runs or coordinate its lifecycle explicitly. Keep
VS-01 open.

## Corrections to the Codex follow-up of 2026-12-02 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-12-02-02.md](docs/sessions/2026-12-02-02.md).
Answers the block "Codex follow-up — 2026-12-02" below. Not accepted yet.
VS-01 remains open.

| Finding | Status | Change | Verified |
| --- | --- | --- | --- |
| F2-01 retry parser: an oversized JSON integer raised `OverflowError` | FIXED, review pending | `_retry_after` checks type, sign and size before any conversion; integers are only compared. Above 10^9: `retry_after_too_large`, sequence ends as `retry_after_exceeds_limit`. `retry_plan` is defensive in the same way. Valid minimum waits are unchanged | New tests through the handler protocol with a real handler process reproduce `OverflowError` on the old code and pass on the new; 69 retry and protocol tests passed |
| E2E modes shared `glowlabs_e2e` | FIXED, review pending | `-Isolated` uses `glowlabs_e2e_isolated`; the script refuses any other name | Marker tables: an isolated run left `glowlabs_e2e` untouched; a standard-mode rebuild left `glowlabs_e2e_isolated` untouched |
| **Found while verifying (new):** `e2e.ps1` and `demo.ps1` stopped a database server that was already running when they refused to start because a port was in use | FIXED, review pending | The "was the database running" fact is recorded before the port checks | Both scripts refused again with the server left running (same process) |

**Incident, stated plainly:** that third defect was triggered during this
session's verification and stopped the PostgreSQL server the owner's demo
uses for about nine minutes (01:22 to 01:31 local time, 2026-12-02). It was
a clean stop; the server was started again, the demo's API answers from its
database, and no data was changed. Any job submitted to the demo in that
window would have failed.

## Codex follow-up — 2026-12-02

Reviewed changes at `2207eb3`. F2-01 needs a retry-parser correction:
an oversized JSON integer raises OverflowError in `_retry_after` instead
of ending retries cleanly. Bound integers before float conversion and
cover the handler protocol and worker outcome with a regression test.

The standard and isolated E2E scripts also share the disposable database
name `glowlabs_e2e`. Running them concurrently on the same engine can
drop the other run's database. Give isolated mode its own database name
before treating the two modes as safe to run side by side.

Owner demo preserved. The synthetic brief and F3 proposal remain separate
from live research. VS-01 remains open.

## Goal form fix, offline F2-01 slice, synthetic brief, F3 proposal — 2026-12-02 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-12-02-01.md](docs/sessions/2026-12-02-01.md).
Nothing below is accepted. VS-01 is **not complete**; its open items are
unchanged ([docs/acceptance/vs01-remaining.md](docs/acceptance/vs01-remaining.md)).

| ID | Status | Done in this session | Pending |
| --- | --- | --- | --- |
| F1-03 | REVIEW | Goal form offers only units valid for the metric, in create and edit, from rules the server publishes (`GET /goal-rules`); Baseline and Target explained in EN/ES; bookings mapping and gap in [docs/goals.md](docs/goals.md) | Owner: add a `bookings` metric? Review |
| F2-01 | REVIEW (offline slice, by owner exception, ADR-026) | Provider contract, deterministic fake, job kind `structured_summary`, migration `0012`, usage with requested and reported model, retry rule that never shortens a provider's minimum wait; 134 tests; [docs/providers.md](docs/providers.md) | Review. Real providers stay gated (F1-07, F0-08): permissions and spending controls for them are open |
| F2-02 | BLOCKED | Nothing. No CLI invoked, no credential read | Its gates |
| F3-01, F3-02, F3-04 | TODO, proposal ready | [docs/proposals/f3-research-slice.md](docs/proposals/f3-research-slice.md): settings, runs and cadence, observations, measures, evidence to brief, metering; official sources listed with what could not be verified. Synthetic example of the output: [docs/examples/synthetic-brief-v1.md](docs/examples/synthetic-brief-v1.md) | Owner: ten decisions in the proposal. No scheduling, Apify call or Meta connection was made |
| F1-07 | BLOCKED (partial) | Nothing new | Real Safari, clean machine, second machine, reboot: NOT RUN |
| F1-02 | REVIEW | Upgrade runbook now ends at `0012` | Owner authorization; application databases are at `0008` |

Checks: backend 516 passed on portable and on Compose; web typecheck clean,
19 unit tests; contract up to date; 62 browser tests (Edge and Chrome) on an
isolated stack next to the owner's running demo; review probes passed.
NOT RUN: `scriptsdemo.ps1` as a whole (ports held by the owner's demo; its
two Python parts ran on an isolated stack), default-mode and Compose browser
runs, the proxy probe.

Review requests: migration `0012` and its downgrade rule; the retry rule
(`retry_plan`); the confinement of the `fake_*` controls; the handler
protocol's `usage` line; `scriptse2e.ps1 -Isolated`.

## Owner walkthrough — 2026-12-01

The owner reported a successful goals and snapshot walkthrough on the local
demo. Boreal only showed its own brand and a direct Aurora brand URL returned
not found. The Aurora viewer could read but not edit. This is partial manual
acceptance evidence for F1-07.

- F1-03 usability follow-up: the goal form allowed Number with Engagement
  rate and rejected it only on submit. Offer compatible units when the metric
  changes and explain baseline and target with a concrete example in EN/ES.
- Check how a reservation goal maps to the existing goal model and its
  source of evidence. Keep engagement separate from actual bookings.

## Codex documentation review — 2026-12-01

Reviewed `6d1a594`. Safari and remaining acceptance checklists are ready
for execution when the environment is available. The upgrade runbook is
ready for an owner-authorized run. Documentation diff check and F2 fixture
JSON parsing passed. No runtime tests were repeated in this review.

F2-01 remains a proposal. Before implementation, resolve the retry policy
when provider guidance exceeds the local backoff cap. Preserve a provider's
minimum wait by either deferring to that time or ending the retry sequence;
do not shorten it to the local cap. Keep simulated failure controls confined
to the fake provider and its test configuration. Requested and reported
models should remain separate optional fields. VS-01 remains open.

## Remaining VS-01 checks prepared; F2-01 proposal v2 — 2026-12-01 (Claude Code): documentation, awaiting review

Evidence: [docs/sessions/2026-12-01-06.md](docs/sessions/2026-12-01-06.md).
No code changed. VS-01 is **not complete**; F2-01 is **not implemented**.

| ID | Status | Prepared in this session | Pending |
| --- | --- | --- | --- |
| F1-07 | BLOCKED (partial) | [Safari checklist](docs/acceptance/safari-checklist.md) for the partner; [remaining checks](docs/acceptance/vs01-remaining.md) with exact steps for a clean Windows installation, a second-machine restore and a reboot test, and what the evidence so far does not prove | **NOT RUN:** real Safari (no Mac, no authorized access path: everything listens on loopback), clean machine, second machine, reboot. Owner: access method; hardware; restart |
| F1-02 | REVIEW | [Upgrade runbook](docs/upgrade-0011.md) now names engine, effective port and database before anything else, verifies the backup on both engines with a stop rule, and states the expected post-upgrade lines | Owner authorization to upgrade the application databases (`0008` to `0011`); permanent database port |
| F2-01 | TODO, proposal v2 ready | [Proposal](docs/proposals/f2-01-ai-provider.md) aligned with the real job, attempt, cancellation and usage contracts; requested and reported model as separate optional fields; six-step implementation sequence with migration `0012`, dependencies and tests; 17 acceptance cases; fixtures v2 | Gate (F1-07, F0-08). Owner: start before VS-01 closes?; flag model mismatch?; who may submit provider jobs. Reviewer: five technical questions in the proposal |
| F3-01, F5-01 | unchanged | Acceptance criteria below ("Integration acceptance additions") preserved as recorded | Not authorized for implementation |

## Codex follow-up — 2026-12-01

Demo shutdown correction accepted at `4be1b2b`. Independently ran the
13-step Compose demo with `-KeepRunning` on loopback port 65432 and ran
the printed stop command in a fresh PowerShell process. Web, API, worker
and Compose PostgreSQL stopped. The volume remained present. VS-01 stays open.

## Demo shutdown correction — 2026-12-01 (Claude Code): FIXED, awaiting independent review

Evidence: [docs/sessions/2026-12-01-05.md](docs/sessions/2026-12-01-05.md).
F1-07 follow-up from the Codex demo review below. `scriptsdemo.ps1
-KeepRunning` now prints one copyable line that stops the demo on the engine
and port it really runs on (Compose or portable) and restores the caller's
overrides; runbook updated. Validated on Compose and on portable PostgreSQL
(loopback port 65432): the printed line, run from a fresh PowerShell
session, stops web, API, worker and the demo's database; the Compose volume
remains; a database server that was already running is left running; the
ordinary demo still stops what it starts. Not independently accepted.
Also in that session, documentation only: acceptance criteria for F3-01 and
F5-01 (under "Integration acceptance additions" below) and a review of the
F2-01 proposal against the existing contracts (13 gaps, questions). F2-01
stays a proposal; VS-01 stays open; application databases untouched at
`0008`.

## Codex demo review — 2026-12-01

Portable VS-01 demo independently verified (13/13). F1-07 follow-up:
document and print the engine override needed to stop a Compose demo left
running with `-KeepRunning`. [Review](docs/reviews/2026-12-01-demo-followup.md).

## Integration acceptance additions — 2026-12-01

- F3-01: GlowLabs-managed Apify credential, operator-only configuration,
  tenant-scoped usage and limits, no customer-supplied token. Customer
  allowances are future plan configuration; pricing and billing stay out of MVP.
- F5-01: brand-scoped Meta connection link generated by an authorized operator
  for manual delivery, or initiated by an authorized client. Bind the OAuth
  callback to the correct organization and brand. Preserve publication approval.

### Future acceptance criteria for those decisions (recorded 2026-12-01, session 05)

Source: "Product direction" in DECISIONS.md. **Not authorized for
implementation by this entry**: no credential is entered, no link is
generated or sent, no provider is called. They become the acceptance of
F3-01 and F5-01 when those tasks are opened; official provider requirements
must be verified first (AGENTS.md).

F3-01, Apify managed by GlowLabs:

1. Only a GlowLabs operator can set, rotate or remove the Apify credential;
   no customer-facing screen or API accepts, shows or returns a token.
2. The credential is stored server-side outside the database dump, the
   export, git and logs; rotation takes effect without redeploying.
3. Every research run is attributed to exactly one organization (and brand
   where it applies); a run cannot be started without that scope.
4. Usage is metered per organization and a per-organization limit is
   enforced before a run starts; concurrent requests cannot exceed it
   together; reaching it refuses the run with a clear message, not an error.
5. The customer-visible allowance (units included in a plan) and the
   internal provider cost are separate records: a customer never sees
   provider cost, and allowance figures are never derived from it.
6. Unknown provider usage or cost is `null` with a reason, never zero; a run
   whose outcome is unknown counts against the limit until reconciled.
7. One organization cannot read another's runs, results, usage or remaining
   allowance.
8. Prices, included amounts, renewal and plan tiers are configuration that
   does not exist yet: nothing in the code assumes a value; commercial
   billing stays out of the MVP.
9. Tests run against a fake; a real run needs explicit authorization and a
   spending limit (existing F3-01 text).

F5-01, Meta connection:

1. An operator with the required permission can create a connection link for
   one organization and one brand; the link is shown for manual delivery and
   nothing is sent by the application.
2. A client user with the required role can start the same flow from their
   dashboard for a brand of their own organization only.
3. The link is single-use, expires, can be revoked, and only a digest of its
   secret is stored (the invitation rules of F1-03 are the model).
4. The OAuth `state` is bound server-side to that organization, brand and
   initiating actor; a callback whose state is unknown, expired, replayed or
   bound to a different session is refused and connects nothing.
5. Consent granted by the client on Meta is attached only to the intended
   organization and brand; it can never land on another tenant or brand,
   also under concurrent flows.
6. Tokens are stored server-side, never shown, logged, exported or included
   in backups handed to others; disconnecting and revocation by the client
   on Meta are both handled.
7. Connecting an account grants no publication: every publication still
   needs a recorded human approval of the exact version (F5-02).
8. Each step is audited without secrets: who generated the link, who
   consented, which organization and brand.
9. Scopes, app review and API versions are verified against Meta's official
   documentation before implementation; mocks do not close the task
   (existing F5-01 text).

## Reproducible upgrade, VS-01 demo, F2-01 proposal — 2026-12-01 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-12-01-04.md](docs/sessions/2026-12-01-04.md).
Base `1b32c84` (ACC-R1, ACC-R2 accepted by Codex). New work here is
implemented and tested by the implementer, **not independently accepted**.
VS-01 is **not complete**.

| ID | Status | Done in this session | Still missing |
| --- | --- | --- | --- |
| ACC-R1, ACC-R2 | ACCEPTED (Codex, `1b32c84`) | Compose validation that was pending: done, green | — |
| F1-01 | REVIEW | Scripts use one effective database port (`doctor.ps1` schema check, `db.ps1` status/start); clear message when Windows has reserved a port; `scriptsdemo.ps1` | Clean-machine install |
| F1-02 | REVIEW | `0008` to `0011` rehearsed on disposable data on both engines with backup, restore and functional checks; owner runbook [docs/upgrade-0011.md](docs/upgrade-0011.md) | The upgrade of the application databases themselves: owner's decision |
| F1-07 | BLOCKED (partial) | Scripted VS-01 demo (13 steps) green on both engines; runbook [docs/demo-vs01.md](docs/demo-vs01.md); full suites and browser suites green on both engines | Real Safari; clean machine; reboot; owner decisions (ADR-010, -014, -015, -023); Codex review |
| F2-01 | TODO, proposal ready | Contract, fixtures and 13 acceptance cases as a proposal: [docs/proposals/f2-01-ai-provider.md](docs/proposals/f2-01-ai-provider.md) (ADR-025). **No code**: its dependencies F1-07 and F0-08 are not met | Decision whether the offline part may start before VS-01 closes; then implementation |

Suites on portable PostgreSQL and on Docker Compose (database on loopback
port 65432 by process override; Windows reserves 55432 on this PC): backend
368 passed, web typecheck + 14 unit tests, Edge + Chrome 56 passed, all
review probes pass. Schema head `0011`; application databases untouched at
`0008`.

## Codex follow-up — 2026-12-01

ACC-R1/R2 accepted at `1b32c84`. Reviewed the session issuance lock and
privilege change, and the authorization check for invitation replacement.
Independent portable run: 12 targeted tests and 2 original probes passed.
Compose remains pending. VS-01 remains open.

## Account corrections — 2026-12-01 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-12-01-03.md](docs/sessions/2026-12-01-03.md).
"FIXED" = corrected and tested by the implementer; **not** independently
accepted. VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| ACC-R1 | F1-03 | FIXED, review pending | Sessions are issued only by `auth_issue_session` (migration `0011`): it locks the user's row and requires the stored hash to be the one just verified, so a login and a password change are serialized in both orders; the runtime role lost `INSERT` on `sessions` |
| ACC-R2 | F1-03 | FIXED, review pending | `invitation_create` applies the withdrawal rule to every open invitation it would replace, before writing, under the organization lock; replacements are audited |

Portable PostgreSQL: backend 368 passed, typecheck, 14 web unit tests, Edge +
Chrome 56 passed; Codex's account probes pass unchanged, earlier probes pass.
**Docker Compose: NOT RUN** (Docker Desktop failed to start on this PC).
Schema head `0011`; application databases untouched at `0008`.

## Codex review — 2026-12-01

F1-03 requires corrections **ACC-R1 (P1)** and **ACC-R2 (P2)** before
acceptance. See [account review](docs/reviews/2026-12-01-accounts.md).
The portable run passed 356 backend and 14 web unit tests plus typecheck.
The two new account probes failed. VS-01 remains open.

## Foundation slices — 2026-12-01 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-12-01-02.md](docs/sessions/2026-12-01-02.md).
Base `b2cd3dc` (accepted). "REVIEW" = implemented and tested by the
implementer on Windows, **not independently accepted**. VS-01 is **not
complete**. This table supersedes the statuses of the same IDs further down.

| ID | Status | Done in this session | Still missing |
| --- | --- | --- | --- |
| F1-01 | REVIEW | Schema compatibility check at start (API, worker, `start.ps1`, `doctor.ps1`), migration `0009`, ADR-022; second checkout on this PC installed and run from a path with spaces; clear refusal for a non-ASCII path | Install on a clean machine; full stack from a non-ASCII path is not possible with portable PostgreSQL |
| F1-02 | REVIEW | Migrations `0009`, `0010`; upgrade from `0009` with data and from empty; downgrade of `0010` refused once account records exist. Application databases backed up (restore verified) and upgraded `0007` to `0008` | `0009` and `0010` on the application databases: needs the owner's go-ahead (backup, then `scripts\migrate.ps1`) |
| F1-03 | REVIEW | Members (list, role, revoke, restore), invitations (single use, expiring, by hand), self-service password change; API, database rules, web (EN/ES), 36 backend tests, 9 browser journeys per browser; ADR-023 | Owner decision on the proposed policies (ADR-023); password recovery, e-mail and administrator reset are deliberately not built |
| F1-05 | REVIEW (partial) | Reconciliation shows the provider operation identity, scheme and fingerprint version (API and Budgets page), ADR-024 | As before: no real metered provider; rate cards, allocation, invoices are F2-05; provisional policies (ADR-014) |
| F1-06 | REVIEW | Export, verify and restore re-run on disposable data on both engines with the new tables; restart persistence on both engines | Retention/deletion policy (F0-06); storage quota; restore on a second machine |
| F1-07 | BLOCKED (partial) | Edge and Chrome: 56 browser tests on portable and on Compose | Real Safari; clean machine; reboot; Codex review; owner decisions |

Suites, portable PostgreSQL and Docker Compose alike: backend 356 passed, web
typecheck + 14 unit tests, Edge + Chrome 56 passed; all review probes pass.
Schema head `0010`; application databases at `0008`.

## Codex follow-up — 2026-12-01: FND-R2b ACCEPTED

Correction review of `b2cd3dc`: no new actionable findings. FND-R2b is accepted,
closing the remaining requested correction in FND-R2. FND-R1, FND-R2a and
FND-R3 remain accepted. Evidence:
[review](docs/reviews/2026-12-01-downgrade-followup.md).
Independent portable run: 309 backend, typecheck, 14 web unit tests and all
review probes pass. This supersedes review-pending statuses below.
VS-01 is not complete. Application backup/migration to 0008 remains pending;
no application database was modified during this review.

## FND-R2b correction — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-03.md](docs/sessions/2026-11-30-03.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. FND-R1, FND-R3 and FND-R2a are accepted by Codex.
VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R2b | FND-R2 / F1-05 | FIXED, review pending | Downgrade of `0008` locks the table and refuses atomically while any version 2 reservation exists (any state); with compatible data it restores the validated `0007` check; explicit `--downgrade` in the migration runner; rollback procedure documented (ADR-021) |

Suites after the correction, portable PostgreSQL and Docker Compose alike:
backend 309 passed, web typecheck + 14 unit tests; the adapted downgrade
probe and all earlier probes pass. Browser suites not rerun (migration-only
change). Application databases untouched, still at `0007`.

## Codex review — 2026-11-30 fingerprint v2 (historical)

FND-R2a accepted at `903872d`; exact Decimal and previous review probes pass.
**FND-R2b — P2 at review**, parent F1-05: make downgrade from 0008 safe in the
presence of v2 reservations (atomic refusal or tested lifecycle compatibility).
One migration owner; acceptance criteria and reproduction in
[the v2 review](docs/reviews/2026-11-30-fingerprint-v2.md).
This supersedes earlier FND-R2a review-pending status; VS-01 stays incomplete.

## FND-R2a correction — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-02.md](docs/sessions/2026-11-30-02.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. FND-R1 and FND-R3 were accepted by Codex. VS-01 is not
complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R2a | FND-R2 / F1-05 | FIXED, review pending | Decimal values canonicalized from sign, digits and exponent (no arithmetic, no decimal context); fingerprint version `v2`; migration `0008` widens the format check only; stored `v1` fingerprints verified in their own form when the request holds no Decimal, refused otherwise (ADR-020) |

Suites after the correction, portable PostgreSQL and Docker Compose alike:
backend 296 passed, web typecheck + 14 unit tests; all Codex probes pass
unchanged. Browser suites not rerun (no browser, API-contract or proxy
change). Schema head `0008`; the application databases are still at `0007`
and need `scripts\backup.ps1` then `scripts\migrate.ps1` before the
application is started with this code.

## Codex follow-up — 2026-11-30 (historical)

Review of `64f1cff`: FND-R1 and FND-R3 accepted within correction scope;
FND-R2 requires **FND-R2a (P2 at review)**, exact context-independent Decimal
fingerprinting with a documented persisted-version compatibility policy.
Dependency: budget fingerprint contract (one implementation owner).
Acceptance criteria and reproducible probes:
[follow-up review](docs/reviews/2026-11-30-foundation-followup.md).
VS-01 remains incomplete. This block supersedes earlier review-pending states.

## Review corrections — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-01.md](docs/sessions/2026-11-30-01.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. Codex's probes pass unchanged. VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R1 | F1-05 | FIXED, review pending | Provider sees only `provider_operation_id` (`glr1-<reservation UUID>`, assigned by the database, immutable) for execute and lookup; migration `0007`; legacy reservations fail closed (ADR-018) |
| FND-R2 | F1-05 | FIXED, review pending | Versioned canonical request fingerprint stored per reservation; changed request, operation type or version conflicts before anything is sent or replayed (ADR-018) |
| FND-R3 | F1-06 | FIXED, review pending | Proxy limits every body by endpoint, counts received bytes, ignores Content-Type, validates Content-Length, times out, cleans up on disconnect (ADR-019) |

Suites after the corrections, portable PostgreSQL and Docker Compose alike:
backend 272 passed, web typecheck + 14 unit tests, Edge + Chrome 38 passed.
Schema head `0007`; both application databases backed up and upgraded.

## Codex review — 2026-11-30: changes requested (historical)

Review: [findings, acceptance criteria and probes](docs/reviews/2026-11-30-foundation.md).
Superseded by the block above; kept as the record of what was requested.

| ID | Parent | Status at review | Required correction |
| --- | --- | --- | --- |
| FND-R1 | F1-05 | P1 | Tenant-safe provider operation identity for execute and lookup; preserve retry identity |
| FND-R2 | F1-05 | P2 | Bind reservation idempotency to a canonical semantic request fingerprint |
| FND-R3 | F1-06 | P2 | Enforce proxy body limits independent of Content-Type and Content-Length |

Dependencies: FND-R1/R2 share the budget contract and should have one owner;
FND-R3 can be corrected independently. Acceptance: review probes green plus
targeted regression tests and the existing suites. No external paid calls needed.

## Foundation completion — 2026-11-28 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-11-28-01.md](docs/sessions/2026-11-28-01.md).
Committed on branch `work/foundation-completion-2026-11-28` (pushed; not
merged). "REVIEW" = implemented and tested on Windows, review pending; it is
not DONE. This table supersedes the statuses of the same IDs further down.

| ID | Status | Implemented and tested in this session | Still missing |
| --- | --- | --- | --- |
| F1-01 | REVIEW | First implementation commit; OpenAPI contract and generated web types with drift checks; isolated browser-test runner | Clean-machine run of the install path |
| F1-02 | REVIEW | Migrations `0004`–`0006` (RLS, composite FKs); upgrade from `0003` with data tested; both application databases upgraded after a backup | — |
| F1-03 | REVIEW (partial) | Brand goals: API, validation, permissions, optimistic concurrency, audit, UI (EN/ES); 33 tests + browser test | User/membership management; password change |
| F1-04 | REVIEW | Unchanged; R1–R3 regression tests still pass | — |
| F1-05 | REVIEW (partial) | Budgets, reservations, ledger, reconciliation, job-end trigger, expiry sweep, internal view (EN/ES); 29 tests with a fake provider | No real metered provider uses it yet; rate cards, allocation, invoices are F2-05; provisional policies need the owner (ADR-014) |
| F1-06 | REVIEW | Asset store, streamed uploads with limit and content checks, authorized download, immutability, export/restore with verification, cleanup tool, UI (EN/ES); 55 tests + browser tests | Retention/deletion policy (F0-06); storage quota; restore on a second machine |
| F1-07 | BLOCKED (partial) | Edge and Chrome: 32 browser tests on the Compose engine | Real Safari (needs a Mac and authorized remote access); Codex review of this branch; items above |

Suite on Docker Compose: backend 233 passed, web typecheck + 4 unit tests,
Edge + Chrome 32 passed. VS-01 is **not complete**. Next: Codex review of the
branch; owner decisions listed in the handoff.

## Follow-up review — 2026-11-27

Codex accepts corrections R1/R2 (F1-04), R3 (F1-05) and runtime repair (F1-01).
Independent validation: 112 backend tests, typecheck, 3 i18n tests and 3 review
probes pass on portable PostgreSQL using project Python 3.12.13. See
docs/reviews/2026-11-27-vs01-followup.md. These findings are closed; existing
feature gaps and unexecuted platform/operational checks remain open. No commit
made in the follow-up review; changes are ready for an implementation commit,
not for declaring VS-01 complete.


## Review corrections — 2026-11-27 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-11-27-02.md](docs/sessions/2026-11-27-02.md).
Uncommitted. This supersedes the "requires corrections" notes in the block
below; statuses in the table further down still say REVIEW, which is correct.

| Item | Status | Result |
| --- | --- | --- |
| R1 cancellation vs failure (F1-04) | REVIEW | Fixed in `queue.fail_attempt`; 12 tests incl. both concurrent orders and real-worker crash/shutdown |
| R2 lease expiration (F1-04) | REVIEW | Row lock + `clock_timestamp()` guard on every worker write; 21 tests incl. expiry during a lock wait |
| R3 abandoned-attempt usage (F1-05) | REVIEW | Migration `0003`; 7 tests + upgrade test from an existing 0002 database |
| Python environment (F1-01) | REVIEW | Runtime moved to `.local\python`; `doctor.ps1` detects the failure mode. Needs confirmation from Codex's own process |
| Suite | — | Backend 112 passed, i18n 3, Edge + Chrome 20 (Compose); backend 112 (portable); review probes 3 passed |

Still open for VS-01: follow-up review and first commit; real Safari; owner's
database engine choice; F1-03/F1-05/F1-06 feature gaps.

## Codex review — 2026-11-27: changes requested

F1-04 requires corrections R1/R2 (cancel-versus-failure race and expired lease
guards); F1-05 requires R3 (unknown usage for abandoned attempts). All three
were reproduced against a dedicated review database. F1-01 also needs repair
of the local venv launcher: referenced Python 3.12.13 is missing. See
[review report](docs/reviews/2026-11-27-vs01.md). Do not treat the previous
green suite as covering these cases. No implementation commit made; VS-01
remains open. Fix and rerun tests before the next integration review.


## Status after VS-01 implementation session (2026-11-26)

English from here on for new entries (owner's instruction). This block is the
current state; the table below keeps the original task text, with statuses
updated. REVIEW means implemented and tested on Windows, awaiting Codex review;
it is not DONE. Evidence: docs/sessions/2026-11-26-01.md. Owner: Claude Code
session 2026-11-26-01, base commit e9802df, work uncommitted in the shared tree.

| ID | Status | What exists | What is missing |
| --- | --- | --- | --- |
| F0-04 | REVIEW (partial) | Versions resolved from registries, `uv.lock` and `pnpm-lock.yaml`, licenses read from installed packages, `pnpm audit` clean | Python advisory audit, SBOM, image digest |
| F0-05 | REVIEW (partial) | Docker Desktop 4.100.1 installed by the owner on 2026-11-27; Compose database run and tested, image pinned by digest. Portable PostgreSQL 17.12 also available (ADR-010 proposed) | Owner choice of server engine; pgvector; start after reboot |
| F1-01 | REVIEW | Git repo, scaffold, isolated Python/Node deps with locks, PowerShell doctor/bootstrap/start/stop | Clean-machine run of the install path |
| F1-02 | REVIEW | Migrations from empty and stepwise, roles, RLS, composite FKs, two-tenant fixtures; 14 DB isolation tests; full suite also passed on the Compose engine (2026-11-27) | — |
| F1-03 | REVIEW (partial) | Login, revocable sessions, CSRF, RBAC, organizations, brands (API + UI), negative tests | Goals; user/membership management; password change |
| F1-04 | REVIEW | Queue with claim/lease/fencing/heartbeat, cancellation of the process tree, bounded retry, dead-letter; crash and stale-commit tests | — |
| F1-05 | REVIEW (partial) | Audit events, usage events with NULL + reason, job/result/usage views | Budget reservations; cost dashboard |
| F1-06 | TODO (partial) | Database backup/restore scripts with checksum; restore test | Asset store, uploads, asset export |
| F1-07 | BLOCKED (partial) | End-to-end demo on Windows; Edge and Chrome browser tests | Real Safari (needs a Mac and authorized remote access); items above |

VS-01 is not complete. Next executable tasks: Codex review; owner choice of
database engine; then the F1-03/F1-05/F1-06 gaps or F2-01.

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

## Cambios efectivos del backlog (ADR-009)

- F0-05: comprobar Docker/Compose en Windows. Eliminar identificación de Mac, imágenes ARM64 y pruebas de instalación Mac como dependencias.
- F1-01: scaffold y scripts PowerShell Windows; eliminar scripts POSIX y matrix CI multiplataforma del alcance.
- F1-07: aceptación con servidor Windows, aislamiento, jobs y restore en Windows. Mac solo cliente web.
- F2-02: priorizar Claude Code OAuth en host Windows con datos sintéticos; sin pruebas CLI Mac/Linux. Codex queda como adaptador posterior del plan, sin bloquear el primer slice IA.
- F4-02: render CPU Windows y aceleración opcional; reproducción Safari/Chrome desde cliente Mac. Eliminar render local Mac.
- F6-02: acceso remoto autenticado necesario antes de la demo compartida, backups y recuperación Windows; eliminar restore cruzado Mac.
- F7-01: fuera del alcance y sin trabajo Linux planificado. No construir despliegue futuro anticipadamente.
- Próxima tarea ejecutable: diagnóstico técnico Docker/Compose; después scaffold de VS-01. No pedir nuevamente aprobación del alcance funcional ni de esta topología.

## Repriorización propuesta de piloto compartido

ADR-008: priorizar PC servidor Windows → navegador Mac → futuro Linux. F0-05: verificar motor Docker existente (Desktop aparece en Inicio); Mac local completo deja de ser bloqueo del piloto si se adopta la propuesta. F1-07/F4/F6: distinguir smoke servidor Windows y pruebas Safari/Chrome remotas de ejecución local Mac aplazada. Adelantar diseño de acceso remoto autenticado de F6-02 antes de invitar a la socia. F0-08: OAuth Claude elegido, queda principal/condiciones compartidas y login real. F3-01: presupuesto tentativo Apify 20 USD/mes, pendiente de Actor/límites y verificación de cuenta. No hay ejecución ni gastos autorizados por este cambio documental.


Actualizado: 2026-11-25. Todas las tareas de implementación están pendientes de revisión del plan. Estados: DONE (con evidencia), READY (dependencias resueltas), TODO (no iniciada), BLOCKED (impedimento concreto), REVIEW (artefacto preparado). No interpretar documentación como funcionalidad implementada.

Cada ID requiere responsable, rama/base, archivos asignados y evidencia al activarse. Ahora el único responsable activo es la sesión de planificación, y no existe Git. Las dependencias de una fase incluyen su puerta de salida, además de las indicadas por tarea.

| ID / estado | Tarea y subtareas | Depende de | Aceptación y pruebas |
| --- | --- | --- | --- |
| F0-01 DONE | Leer seis documentos; inventariar workspace, herramientas, auth sin secretos | — | ENVIRONMENT_AND_RESEARCH.md; confirmar ausencia de código/Git y límites de inspección |
| F0-02 DONE | Confirmar alcance con propietario; registrar skill y Mac pendientes | — | Alcance aprobado por socia según propietario; no fingir recepción de skill ni datos del Mac |
| F0-03 REVIEW | Plan, backlog, contratos preliminares y ADRs; protocolo de sesiones | F0-01 | Documentos enlazados; propuesta reversible; sin implementación |
| F0-04 REVIEW (partial) | Resolver stack; auditar librerías auth/secretos, licencias transitivas, releases y avisos de seguridad; fijar locks/digests | Revisión plan | Matriz exacta instalada en entornos limpios; SBOM/avisos; ninguna dependencia flotante de producción |
| F0-05 BLOCKED | Elegir backend Docker Windows; identificar Mac; comprobar imágenes ARM64/AMD64 | B01/B02 | Docker/Compose + extensión vector operativos en ambos; manifiestos registrados; sin emulación obligatoria |
| F0-06 TODO | Cerrar RBAC, amenazas, política de retención y salida de datos; elegir almacén de secretos por SO | F0-03 | Revisión de escenarios de fuga/SSRF/injection; flujo revocación/restore; sin claves en repositorio |
| F0-07 BLOCKED | Recibir skill de socia; inventariar reglas, herramientas, ejemplos y derechos; construir rúbrica | B03 | Revisión con socia, casos de prueba autorizados y criterios creativos explícitos |
| F0-08 BLOCKED | Precisar planes IA y principal de ejecución; términos uso local/compartido y límites | B04 | Matriz permitido/pendiente por proveedor y topología; no deducir autorización contractual del login |
| F1-01 REVIEW | Repo local y scaffold; Python aislado, pnpm/uv locks; scripts doctor/bootstrap/start/stop y CI | F0-03/F0-04 | Instalación limpia y paths Unicode/espacios Windows/Mac; test Linux de lógica portable; secretos ignorados |
| F1-02 REVIEW | Compose DB, schemas, Alembic, roles DB, RLS y fixtures dos tenants | F1-01/F0-05 | Migración desde vacío y desde versión anterior; rol app no evade RLS; FKs cruzadas rechazadas |
| F1-03 REVIEW (partial) | Login/sesiones/RBAC; organización, marca y objetivo con UI/API | F1-02/F0-06 | E2E login, logout/revocación, CSRF y permisos negativos en lectura/escritura |
| F1-04 REVIEW | Cola DB; claim/lease/fencing, heartbeat, cancelación, reintento acotado y dead-letter | F1-02 | Dos workers compiten sin doble efecto; matar worker, recuperar lease, rechazar resultado obsoleto; cancelar árbol de procesos |
| F1-05 REVIEW (partial) | Ledger básico, auditoría, reservas y vista de job/resultado | F1-03/F1-04 | Eventos únicos, acceso tenant, null explícito; cancelación libera reservas; concurrencia no sobreasigna presupuesto |
| F1-06 TODO (partial) | Asset store local; manifest/hash, upload con límites; export/restore sin secretos | F1-02/F1-03 | Traversal y symlink denegados; originales intactos; restaurar DB+assets consistente; detectar checksum corrupto |
| F1-07 BLOCKED (partial) | Integrar demo VS-01 y matriz de instalación | F1-03..06 | Snapshot determinista end-to-end; evidencia Windows/Mac; instalación desde cero y restore cruzado |
| F2-01 TODO | AIProvider y proveedor fake; detección versión/auth/capacidades; errores tipados | F1-07/F0-08 | Fake reproduce timeout, auth_required, salida malformada, rate limit y uso ausente sin llamadas externas |
| F2-02 BLOCKED | Adaptadores Codex/Claude; JSON schema, proceso aislado, cancelación y cuotas por usuario | F2-01/B04 | Smoke real con datos sintéticos autorizados en Windows/Mac; cero tokens internos leídos; validar status además de exit code |
| F2-03 TODO | Registry skills; hashes, allowlists, DAG y router; benchmark ciego de candidatos | F2-02 | Selección reproducible; caída de proveedor sin fuga/fallback no autorizado; escalado y concurrencia limitados; calidad mínima aprobada |
| F2-04 TODO | Memoria versionada, full-text, embeddings local evaluado, retrieval y context manifest | F1-02/F2-01/B05 | Fixture histórico con fechas/conflictos; recuperar evidencia correcta; tenant adversarial; recall medido con umbral acordado |
| F2-05 TODO | Uso normalizado, suscripciones, rate cards, asignación, reconciliación y dashboard interno | F1-05/F2-02 | Factura sintética reconciliada; shared research asignado una vez; proyección no suma como gasto; null no convertido a cero |
| F2-06 TODO | VS-02 brief de marca con memoria, salida validada y revisión humana | F2-03..05 | Decisión antigua citada, esquema válido, feedback con scope, métricas coste/calidad; sin publicación |
| F3-01 BLOCKED | Seleccionar Actor Apify/version/schema/precio; permisos fuentes, caché, cuotas y retención | F2-06/B06 | Contratos con fixtures; run autorizado con límite; registrar costes y procedencia; no actor arbitrario por LLM |
| F3-02 TODO | Research normalizado, dedup, baseline y clasificación de evidencia | F3-01 | Duplicado no duplica coste atribuible; dato ausente no cero; datos privados nunca en caché pública |
| F3-03 TODO | Escenas/audio/transcripción/frame sampling adaptativo y evaluación multimodal | F3-02/B05 | Evaluar material con derechos; cortes y eventos relevantes cubiertos; precisión y coste medidos CPU; sin promesas de causalidad |
| F3-04 TODO | VS-03 oportunidades, guion, brief de rodaje, calendario y chat contextual | F3-03 | Fuentes enlazadas; tenant/cliente explícito; hechos vs hipótesis; aceptación humana registrada |
| F4-01 BLOCKED | Contrato EDL definitivo, validadores y prototipo creativo mínimo | F0-07/F3-04 | Reglas de socia mapeadas a operaciones soportadas; rechazar assets/rangos/herramientas no permitidos |
| F4-02 TODO | Render CPU, subtítulos/audio, previews y QA; aceleración opcional/fallback | F4-01 | Render real Windows/Mac, H.264/AAC reproducible funcionalmente; medir sync/duración; fallo GPU cae a CPU |
| F4-03 TODO | Edición perfil y adaptación de referencia; versiones y caché de segmentos | F4-02 | Ambos modos con material propio; rights manifest; cache invalida por inputs/perfil/modelo; render completo si parcial inviable |
| F4-04 TODO | Reproductor, comentarios timestamp, corrección escrita, comparación, revert y aprobación | F4-03 | Safari/Chrome reales; corrección preserva versión; cambio relevante invalida aprobación; sin timeline manual |
| F5-01 BLOCKED | Seleccionar login/API Meta, app, scopes, review, secretos y cuenta test | B07/F0-06 | Consentimiento y renovación/revocación probados; permisos/version reales registrados; mocks no cierran tarea |
| F5-02 TODO | Scheduler durable, zona horaria/DST, outbox y publicación/reconciliación | F4-04/F5-01 | Solo versión aprobada; timeout tras aceptación no duplica; cuenta equivocada bloqueada; expiración manejada |
| F5-03 TODO | Insights, snapshots, objetivos/conversiones, informes y experimentos | F5-02 | Permisos/métrica/periodo trazables; unavailable distinto de cero; ventas no inferidas de likes |
| F5-04 TODO | Comparar con baseline Metricool usando funciones reales de la agencia | F5-03 | Tabla de sustitución/parcial/fuera de MVP con evidencia; no retirar Metricool por paridad supuesta |
| F6-01 TODO | Piloto con socia; ejecución local, material autorizado y conjunto representativo | F1..F5 completas | Rúbrica creativa acordada; aceptación, revisiones, horas y coste por aprobado medidos sin cuota prometida |
| F6-02 TODO | Acceso remoto opcional, hardening, borrado, backup y recuperación operativa | F6-01/autorización remoto | HTTPS/VPN aprobado; restauración ensayada; secretos reautorizados; controles de egress/SSRF y logs comprobados |
| F6-03 TODO | Cierre de piloto y priorización por evidencia | F6-01/F6-02 | Aprobación de operación, límites/documentación/handoff; problemas pendientes visibles |
| F7-01 TODO (fuera MVP) | ADR de despliegue Linux, storage remoto, workers y capacidad | Piloto + nueva decisión | Plan de migración/reversión, backup portable, smoke Linux; billing requiere alcance independiente |

## Definition of Done

Una tarea solo pasa a DONE con criterio aceptado, tests pertinentes ejecutados, evidencias con SO/arquitectura/versiones, revisión, documentación y riesgos residuales. “No ejecutado” no equivale a “pasa”. Las decisiones de negocio/creativas pendientes no se resuelven suponiendo aprobación. No cerrar fases de plataforma con pruebas exclusivamente de navegador remoto.
