# Inicio de sesión Codex

## Current state — 2026-12-15, session 02 (Claude Code)

Read [docs/sessions/2026-12-15-02.md](docs/sessions/2026-12-15-02.md) and
[docs/pilot-runbook.md](docs/pilot-runbook.md).

- **Reviewed:** commits `4353084` and `68ed317`, by a separate reviewing
  agent. No critical or high finding; 13 medium and low, 12 fixed.
- **New, awaiting independent review, stand-in for Meta only:**
  - Rate limits on the public client-link endpoints.
  - A client link can no longer replace a brand's connection: another
    account waits until a member approves or rejects. First connection and
    renewal of the same account stay immediate. ADR-031.
  - History import fixes: resume at a shared second, counters, rate-limited
    insights, lock order.
- **Prepared, rehearsed on the stand-in:** disposable pilot database
  `glowlabs_pilot`, `scripts\pilot.ps1`, `scripts\pilot_smoke.py`.
- **Pending the owner:** Meta configuration, an HTTPS origin, live settings,
  public exposure, application database upgrade.
- Schema head is **`0017`**. Application databases are still at `0008`; not
  touched.

## Earlier state — 2026-12-15, session 01 (Claude Code)

Read [docs/sessions/2026-12-15-01.md](docs/sessions/2026-12-15-01.md); it
starts with a two-browser demo path.

- **New, awaiting independent review (not accepted), stand-in for Meta
  only, never run against Meta:**
  - **Client connection link.** An agency member generates an expiring,
    revocable, single-use link for a brand; the client authorizes from their
    own browser without a GlowLabs account.
  - **History import.** A background job that walks the account's media page
    by page with a checkpoint, a per-run limit, cancel and resume. The quick
    sync of the latest 25 is kept.
  - [docs/instagram.md](docs/instagram.md), ADR-030.
- **New, local and synthetic:** a Reel analysis demo, `scripts\demo_reels.ps1`.
  Rule-based, no language model, no real footage.
- **Prepared, not started:** competitor benchmarking with Apify and Meta Ads
  reporting: [docs/proposals/work-packages-2026-12-15.md](docs/proposals/work-packages-2026-12-15.md).
- **Blocked on the owner for a live pilot:** everything listed on
  2026-12-14, plus: a client link needs GlowLabs reachable over HTTPS from
  the client's network, and a client outside the Meta app's roles needs live
  mode and advanced access. docs/instagram.md, "Requirements for a live
  pilot with a client link".
- Schema head is **`0016`** (`instagram_invitations`,
  `instagram_invitation_states`, `instagram_imports`, job kind
  `instagram_history`). Application databases are still at `0008`; not
  touched.
- New settings `GLOWLABS_INSTAGRAM_IMPORT_*` and
  `GLOWLABS_INSTAGRAM_HISTORY_ATTEMPT_TIMEOUT_SECONDS` in `.env.example`;
  `.env` not touched. No new dependency.
- Checks: backend 866 passed; web 66 unit tests; 120 browser tests; whole
  demo passed; Reel demo passed, 16 tests. NOT RUN: anything against Meta,
  Apify or any provider, Safari, clean machine, second machine, reboot,
  Docker Compose.
- VS-01 remains open. Nothing was sent, published, paid for or exposed.

## Current state — 2026-12-14, session 01 (Claude Code)

Read [docs/sessions/2026-12-14-01.md](docs/sessions/2026-12-14-01.md); it
starts with a demo path.

- **New, awaiting independent review (not accepted):** the read-only
  Instagram connection of a brand, through Meta's Unified Login, and a
  read-only sync of profile and recent posts. Built and tested against a
  stand-in for Meta only; **never run against Meta**.
  [docs/instagram.md](docs/instagram.md), ADR-029.
- **Blocked on the owner for the first live read:** a compatible Unified
  Login configuration in the Meta app, an HTTPS address for the callback
  `/api/v1/meta/oauth/callback`, the tester role, the values in `.env`, and
  the application database upgrade. Exact steps: docs/instagram.md, "Setup
  that remains".
- **Prepared, not started:** comments → inbox, publishing, research and
  editing: [docs/proposals/work-packages-2026-12-14.md](docs/proposals/work-packages-2026-12-14.md).
  Each needs its own authorization. Three owner decisions are named there.
- Schema head is **`0015`** (`meta_oauth_states`, `instagram_connections`,
  `instagram_media`, job kind `instagram_sync`). Application databases are
  still at `0008`; not touched.
- New settings (`GLOWLABS_META_*`, in `.env.example`); `.env` not touched.
  New dependency `cryptography`. With `GLOWLABS_META_MODE` unset, connecting
  is refused.
- Checks: backend 818 passed; web 47 unit tests; 90 browser tests; whole
  demo passed. NOT RUN: anything against Meta or any provider, Safari,
  clean machine, second machine, reboot, Docker Compose.
- VS-01 remains open. Nothing was sent, published, paid for or exposed.

## Current state — 2026-12-05, session 01 (Claude Code)

Read [docs/sessions/2026-12-05-01.md](docs/sessions/2026-12-05-01.md); it
starts with a demo path.

- **New, awaiting independent review (not accepted):** the offline
  conversation workflow. A synthetic Instagram comment containing `price`
  goes through a policy gate, records one simulated reply (never sent), one
  lead and one handoff ([docs/conversations.md](docs/conversations.md),
  ADR-028). Job kind `conversation_flow`, migration `0014`.
- **Everything in it is simulated.** No Instagram account, no webhook, no
  message, no provider. The messaging rules are placeholders, not verified
  against Meta.
- Parts adapted from ZernFlow (MIT): see
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Upstream checkouts live
  outside the repository, in `Desktop\GlowLabs-upstream`, read-only.
- **Schema head is `0014`.** Application databases untouched at `0008`.
- **VS-01 is open.** Safari, clean machine, second machine, reboot: NOT RUN.
- **Not done and not authorized:** the direct Meta pilot (OAuth, webhook,
  live sending), changes to the Meta app, real providers, Apify, editing.
- A demo stack was left running at <http://127.0.0.1:3100> with this
  session's code (stop command in the handoff).
- The owner's uncommitted documents (`MASTER_SPEC.md`, `ROADMAP.md`, parts of
  `BACKLOG.md` and `DECISIONS.md`, the reuse roadmap, `apps/landing/`) are
  in the working tree and were not committed by this session.

## Current state — 2026-12-02, session 03 (Claude Code)

Read [docs/sessions/2026-12-02-03.md](docs/sessions/2026-12-02-03.md); it
starts with a five-minute demo path.

- **New, awaiting independent review (not accepted):**
  - goal form: count metrics (Reach and the like) take Number only; Revenue →
    Reach clears Money and the currency; the form cannot be sent while the
    rules are loading or failed ([docs/goals.md](docs/goals.md));
  - a fake provider's failure is shown as simulated, no action needed
    ([docs/providers.md](docs/providers.md));
  - offline Evidence → Brief: job kind `evidence_brief`, contract
    `evidence_brief.v1`, migration `0013`, brand page → goal → brief
    ([docs/briefs.md](docs/briefs.md), ADR-027). Synthetic evidence, fixed
    template, fake provider only.
- **Schema head is `0013`.** Application databases untouched at `0008`.
- **VS-01 is open.** Safari, clean machine, second machine, reboot: NOT RUN.
- **Not done and not authorized:** real providers, CLI calls, Instagram
  Skills, audiovisual analysis, Apify, Meta, the editing engine.
- The owner's demo was left running on the code of `b00fb40`; it must be
  restarted to show this session (command in the handoff).
- Wanted from the owner and the partner: feedback on the brief's hook, shots
  and call to action (questions in docs/briefs.md).

## Current state — 2026-12-02, session 02 (Claude Code)

Read [docs/sessions/2026-12-02-02.md](docs/sessions/2026-12-02-02.md).

- **Fixed, awaiting Codex review:** the two findings of the Codex follow-up
  of 2026-12-02 (oversized `retry_after_seconds`; shared E2E database name),
  and a third defect found while verifying them (`e2e.ps1` and `demo.ps1`
  stopped an already running database server when refusing to start).
- **Incident:** that third defect stopped the database server of the owner's
  demo for about nine minutes during verification. Restarted; no data
  changed. Details in the handoff.
- Everything of session 01 below is still awaiting review. VS-01 is open.
  Application databases untouched at `0008`; `.env` unedited.

## Current state — 2026-12-02, session 01 (Claude Code)

Read [docs/sessions/2026-12-02-01.md](docs/sessions/2026-12-02-01.md).

- **New code, awaiting Codex review (not accepted):** goal form units and
  help text ([docs/goals.md](docs/goals.md)); the offline F2-01 slice with
  the deterministic fake provider, migration `0012`
  ([docs/providers.md](docs/providers.md), ADR-026);
  `scripts\e2e.ps1 -Isolated`.
- **New documents:** a synthetic evidence-to-brief example
  ([docs/examples/synthetic-brief-v1.md](docs/examples/synthetic-brief-v1.md))
  and the F3 research proposal
  ([docs/proposals/f3-research-slice.md](docs/proposals/f3-research-slice.md)).
  Proposals only.
- **Schema head is `0012`.** Application databases are untouched at `0008`;
  upgrading needs the owner ([docs/upgrade-0011.md](docs/upgrade-0011.md)).
- **VS-01 is open.** Real Safari, clean machine, second machine, reboot:
  NOT RUN.
- **Not done and not authorized:** real providers, CLI calls, credentials,
  paid calls, scheduling, Apify, Meta, OAuth links, the editing engine.
- The fake provider is off unless `GLOWLABS_AI_PROVIDER=fake`; only the demo
  and test stacks set it.
- A demo the owner started before this session was left running. Restart it
  before using it again.
  The blocks below are earlier states.

## Current state — 2026-12-01, session 06 (Claude Code)

Read [docs/sessions/2026-12-01-06.md](docs/sessions/2026-12-01-06.md).
Documentation only in that session; no code changed.

- **Accepted / verified by Codex:** FND-R1 to R3, ACC-R1, ACC-R2, the VS-01
  demo (portable and Compose), the demo shutdown correction (`4be1b2b`).
- **New, awaiting review:** [Safari checklist](docs/acceptance/safari-checklist.md);
  [remaining VS-01 checks](docs/acceptance/vs01-remaining.md) with steps for
  clean install, second-machine restore and reboot; a tightened
  [upgrade runbook](docs/upgrade-0011.md); the
  [F2-01 proposal, version 2](docs/proposals/f2-01-ai-provider.md), with an
  implementation sequence and fixtures matching the real contracts.
- **NOT RUN:** real Safari (no Mac and no authorized access path exists:
  all services listen on loopback), clean Windows machine, second machine,
  reboot. **VS-01 is open.**
- **Owner input needed:** access method for the Mac; authorization to
  upgrade the application databases (`0008` to `0011`); permanent database
  port (Windows reserves 55432 here); hardware and a restart for the pending
  checks; three F2-01 decisions; ADR-010, -014, -015, -023; F0-08.
- F2-01 is a proposal: no provider code exists. Apify and Meta: acceptance
  criteria only, in BACKLOG.
- Services stopped; `.env` unedited; application databases untouched.
  The blocks below are earlier states.

## Codex follow-up — 2026-12-01

Demo shutdown correction accepted at `4be1b2b`. Independent Compose run:
13 steps passed. The printed command stopped the stack from a fresh
PowerShell session and preserved the volume. Application upgrade and
remaining VS-01 gates are pending. F2-01 remains a proposal.

## Current state — 2026-12-01, session 05 (Claude Code)

Read [docs/sessions/2026-12-01-05.md](docs/sessions/2026-12-01-05.md).

- **Accepted / verified by Codex so far:** FND-R1 to R3, ACC-R1, ACC-R2; the
  portable VS-01 demo (13 steps) was independently verified at `0a1a94b`.
- **Awaiting independent review:** the demo shutdown correction
  (`scripts\demo.ps1 -KeepRunning` prints a stop line that names the engine
  and port; [docs/demo-vs01.md](docs/demo-vs01.md)). Validated by the
  implementer on Compose and portable, port 65432.
- **Documentation only:** future acceptance criteria for the owner's Apify
  and Meta direction (BACKLOG, F3-01 and F5-01; nothing implemented, no
  credentials, no provider calls); the F2-01 proposal reviewed against the
  existing job, tenant and usage contracts
  ([gaps and questions](docs/proposals/f2-01-ai-provider.md)).
- **Unchanged:** application databases at `0008` (upgrade to `0011` needs
  the owner's authorization, [docs/upgrade-0011.md](docs/upgrade-0011.md));
  Windows reserves port 55432 on this PC; F2-01 is a proposal; **VS-01 is
  open** (real Safari, clean-machine install, reboot: NOT RUN).
- Services stopped. The blocks below are earlier states.

## Current state — 2026-12-01, session 04 (Claude Code)

Read [docs/sessions/2026-12-01-04.md](docs/sessions/2026-12-01-04.md).

- **Accepted by Codex:** FND-R1 to R3 (incl. R2a, R2b), ACC-R1, ACC-R2.
- **This session, awaiting review:** script fixes so every command uses the
  same effective database port, with a clear message when Windows has
  reserved it; the `0008` to `0011` upgrade rehearsed on disposable data on
  both engines; a scripted VS-01 demo (`scripts\demo.ps1`,
  [docs/demo-vs01.md](docs/demo-vs01.md)); the owner's upgrade runbook
  ([docs/upgrade-0011.md](docs/upgrade-0011.md)); an F2-01 **proposal**
  without code ([docs/proposals/f2-01-ai-provider.md](docs/proposals/f2-01-ai-provider.md)).
- **Compose:** Docker Desktop works again; the Compose checks that were
  pending for ACC-R1/R2 ran and passed, as did everything else.
- **Tests, both engines:** backend 368, typecheck, 14 web unit, Edge +
  Chrome 56, all review probes, demo 13 steps.
- **Port:** Windows reserves 55365-55464 on this PC, which contains the
  configured 55432. Runs used `GLOWLABS_TEST_OVERRIDES=GLOWLABS_DB_PORT=65432`.
  `.env` unchanged; the owner has to choose a permanent port or wait for the
  reservation to go away.
- **Application databases:** untouched at `0008`; the code needs `0011`. The
  upgrade is the owner's decision; commands in docs/upgrade-0011.md.
- **VS-01 is not complete:** real Safari, clean-machine install, reboot test
  and owner decisions remain. F2 implementation has not started.
- Services stopped. The blocks below are earlier states.

## Codex follow-up — 2026-12-01

ACC-R1 and ACC-R2 accepted at `1b32c84` within the correction scope.
Independent portable PostgreSQL validation on loopback port 65432:
12 targeted tests and both original account review probes passed.
PostgreSQL was stopped afterwards. Compose remains unverified for these
fixes because Docker Desktop could not start in the implementation session.
The application databases remain at the reported revision 0008.

## Current state — 2026-12-01, session 03 (Claude Code): ACC-R1 and ACC-R2 fixed, awaiting review

Read [docs/sessions/2026-12-01-03.md](docs/sessions/2026-12-01-03.md). Both
findings of the account review are corrected in migration `0011` and one
change in the login handler; neither is independently accepted. Codex's
account probes pass unchanged. Portable PostgreSQL: backend 368, typecheck,
14 web unit, Edge + Chrome 56, all earlier probes. **Docker Compose was not
run**: Docker Desktop failed to start (its own error, unrelated to the
project); do not use its "Reset to factory defaults", which would delete the
Compose volume. Windows currently reserves TCP port 55432: tests ran on
loopback port 65432 through `GLOWLABS_TEST_OVERRIDES=GLOWLABS_DB_PORT=65432`;
`.env` is unchanged. Application databases are untouched at `0008`; the code
needs `0011` (`scripts\backup.ps1`, then `scripts\migrate.ps1`, per engine,
when the owner decides). Services stopped. VS-01 is **not complete**. The
blocks below are earlier states.

## Latest review — 2026-12-01

Codex reviewed `4717ef4` and requested two account corrections before
accepting F1-03. See [findings and evidence](docs/reviews/2026-12-01-accounts.md).
The application databases remain at the reported revision 0008. The review
used a temporary loopback port because Windows excluded the configured port.

## Current state — 2026-12-01, session 02 (Claude Code): new slices await review

Read [docs/sessions/2026-12-01-02.md](docs/sessions/2026-12-01-02.md) first;
it is written as checkpoints. Everything below this block is history.

- **Accepted by Codex** (review of `b2cd3dc`): FND-R1, FND-R2, FND-R2a,
  FND-R2b, FND-R3.
- **New, implemented and tested, awaiting Codex review, not accepted:**
  schema compatibility check at start (ADR-022, migration `0009`); members,
  invitations and password change (ADR-023, migration `0010`,
  [docs/accounts.md](docs/accounts.md)); provider operation identity in
  reconciliation (ADR-024). The policies in ADR-023 are proposals the owner
  has not approved.
- **Tests** on portable PostgreSQL and on Docker Compose: backend 356,
  typecheck, 14 web unit, Edge + Chrome 56, all review probes. Export and
  restore, restart persistence and a second-checkout install (path with
  spaces) were exercised on disposable data.
- **Application databases:** both engines backed up (restore verified) and
  upgraded from `0007` to `0008`, as the owner authorized. The code's schema
  head is now `0010`, so `scripts\start.ps1` **refuses to start** until, per
  engine, `scripts\backup.ps1` and `scripts\migrate.ps1` are run. That
  upgrade was not authorized in this session and was not done.
- **State:** services stopped, ports closed, `.env` unedited (engine
  `portable`), branch `work/foundation-completion-2026-11-28` pushed, not
  merged. **VS-01 is not complete**: real Safari, a clean-machine install, a
  reboot test and the owner's open decisions remain.

## Earlier review — 2026-12-01: FND-R2b accepted by Codex

Follow-up of `b2cd3dc` found no new actionable issues in the correction scope.
Independent portable validation: 309 backend tests, typecheck, 14 web unit
tests and all review probes pass, including the adapted atomic-refusal probe.
See [review](docs/reviews/2026-12-01-downgrade-followup.md).
FND-R1/R2/R2a/R2b/R3 corrections are accepted. VS-01 remains incomplete.
Application databases were untouched; their reported 0007-to-0008 backup and
migration remain pending. Services stopped; no commit, push or merge by Codex.
Earlier implementation and review states below are historical.

## Latest state — 2026-11-30 FND-R2b correction (Claude Code)

FND-R2b is **fixed and awaiting Codex's review**; it is not independently
accepted. FND-R1, FND-R3 and FND-R2a are accepted. Read
[docs/sessions/2026-11-30-03.md](docs/sessions/2026-11-30-03.md) first. The
downgrade of migration `0008` now locks the reservation table and refuses,
changing nothing, while any version 2 reservation exists; with compatible
data it restores the exact `0007` schema. Procedure and its limits:
[docs/budgets.md](docs/budgets.md), "Rolling back migration 0008" (ADR-021).
The downgrade probe was adapted to assert the refusal, as the review allowed;
all other probes pass unchanged. On portable PostgreSQL and on Docker
Compose: backend 309 passed, typecheck, 14 web unit tests. Browser suites not
rerun (migration-only change). **Application databases were not touched and
are still at `0007`:** run `scripts\backup.ps1` and `scripts\migrate.ps1`
before starting the application with this code. Services are stopped; `.env`
was not edited and still selects the portable engine. Branch
`work/foundation-completion-2026-11-28`, not merged. VS-01 is still **not
complete**. The blocks below are earlier states, kept as history.

## Earlier review — 2026-11-30 fingerprint v2

Codex accepts FND-R2a's exact Decimal correction at `903872d`; original probes
pass unchanged. One migration rollback defect remains: **FND-R2b (P2)**.
Downgrade to 0007 succeeds but prevents existing open v2 reservations from
closing. Read [review and acceptance criteria](docs/reviews/2026-11-30-fingerprint-v2.md).
No application migration or rollback was performed. VS-01 remains open.

## Latest state — 2026-11-30 FND-R2a correction (Claude Code)

FND-R2a is **fixed and awaiting Codex's review**; it is not independently
accepted. Read [docs/sessions/2026-11-30-02.md](docs/sessions/2026-11-30-02.md)
first. Decimal values in a request are now fingerprinted exactly and without
any dependence on the decimal context (fingerprint version `v2`); migration
`0008` only widens a format check; fingerprints stored as `v1` are never
rewritten and are either verified in their own form or refused (rules in
[docs/budgets.md](docs/budgets.md), ADR-020). Codex's decimal probes and the
earlier probes pass unchanged. On portable PostgreSQL and on Docker Compose:
backend 296 passed, typecheck, 14 web unit tests. Browser suites were not
rerun (nothing they cover changed). Schema head is `0008`. **The application
databases were not upgraded this time and are at `0007`:** run
`scripts\backup.ps1` and `scripts\migrate.ps1` before starting the
application with this code. Services are stopped; `.env` was not edited and
still selects the portable engine. Branch
`work/foundation-completion-2026-11-28`, not merged. VS-01 is still **not
complete**. The blocks below are earlier states, kept as history.

## Earlier review — 2026-11-30 Codex follow-up

FND-R1 and FND-R3 corrections accepted in review of `64f1cff`. Original
probes pass unchanged. FND-R2 remains open for one reproduced decimal
canonicalization defect, **FND-R2a**: rounding can hide changed inputs and
ambient decimal precision can change the same request's fingerprint. Read
[follow-up findings and acceptance criteria](docs/reviews/2026-11-30-foundation-followup.md).
No production fixes or merge performed. Earlier implementation reports follow.

## Latest state — 2026-11-30 review corrections (Claude Code)

FND-R1, FND-R2 and FND-R3 are **fixed and awaiting Codex's follow-up review**;
none is independently accepted. Read
[docs/sessions/2026-11-30-01.md](docs/sessions/2026-11-30-01.md) first. The
provider now sees only a database-assigned identity per reservation, an
operation key is bound to a fingerprint of its request (migration `0007`,
rules in [docs/budgets.md](docs/budgets.md), ADR-018), and the web proxy
bounds every request body by endpoint (ADR-019). Codex's probes pass
unchanged. On portable PostgreSQL and on Docker Compose: backend 272 passed,
typecheck, 14 web unit tests, Edge + Chrome 38 passed. Schema head is `0007`;
both application databases were backed up and upgraded in place. Services are
stopped; `.env` was not edited and still selects the portable engine. Work is
on branch `work/foundation-completion-2026-11-28`, not merged. VS-01 is still
**not complete**. The blocks below are earlier states, kept as history.

## Earlier review — 2026-11-30: foundation changes requested

Codex reproduced three findings on `740a817`: provider operation keys collide
across tenants (FND-R1), changed request payloads do not conflict (FND-R2), and
JSON content type bypasses the web proxy's upload limit (FND-R3). Read
[the review and reproduction instructions](docs/reviews/2026-11-30-foundation.md).
Correct these before approval; no production fixes or merge were made by Codex.
The earlier implementation results below remain historical evidence, not approval.

## Latest state — 2026-11-28 foundation completion (Claude Code)

The work is now in Git: branch `work/foundation-completion-2026-11-28`, pushed
to `origin` (github.com/humbertoscorza69/GlowLabs), **not merged, Codex review
pending**. Read [docs/sessions/2026-11-28-01.md](docs/sessions/2026-11-28-01.md)
first. Added since the 2026-11-27 review: brand goals (F1-03), operational
budgets with reservations (F1-05, rules in [docs/budgets.md](docs/budgets.md)),
tenant-isolated file storage with export/restore (F1-06), a committed OpenAPI
contract with generated web types, and an isolated browser-test runner
(`scripts\e2e.ps1`). Schema head is `0006`; both application databases were
backed up and upgraded in place. Results on Docker Compose: backend 233
passed, Edge + Chrome 32 passed. Services are stopped; `.env` was not edited
and still selects the portable engine. VS-01 is still **not complete**: review,
real Safari and the owner decisions listed in the handoff are open. The blocks
below are earlier states, kept as history.

## Latest review — 2026-11-27: R1–R3 accepted by Codex

Follow-up completed with no new actionable findings in the correction scope.
Codex independently verified the project Python repair, 112 backend tests,
typecheck, 3 i18n tests and the 3 original probes on portable PostgreSQL.
See [follow-up review](docs/reviews/2026-11-27-vs01-followup.md) and
[handoff](docs/sessions/2026-11-27-03.md). The earlier changes-requested state
is historical. VS-01 remains incomplete; implementation is still uncommitted.


## Latest state — 2026-11-27 review corrections (Claude Code)

R1–R3 from the Codex review are fixed with regression tests, and the project
Python environment is repaired; all of it is **uncommitted, awaiting Codex's
follow-up review**. Read
[docs/sessions/2026-11-27-02.md](docs/sessions/2026-11-27-02.md) first.
Backend suite 112 passed (was 71), i18n 3, Edge + Chrome 20, on the Compose
database; the three review probes pass unmodified. Schema head is now `0003`;
both application databases (Compose and portable) were upgraded in place.
The venv broke because Python had been installed where only one packaged app
could see it; it now lives in `.local\python`. Run `scripts\doctor.ps1` to
check. Services are stopped; `.env` is back on the portable engine. VS-01 is
still not complete (Safari, feature gaps, review). The block below is the
earlier review state, kept as history.

## Latest state — 2026-11-27 Codex review

Review completed with changes requested; implementation remains uncommitted.
Read [review report](docs/reviews/2026-11-27-vs01.md) and
[review handoff](docs/sessions/2026-11-27-01.md) before further implementation.
Three queue regression probes fail (cancellation, lease expiration, abandoned
attempt usage). The project venv's base interpreter is also missing; diagnostic
probes used a different installed Python 3.12, explicitly not a full-suite
revalidation. No production source changed. Review DB removed and local DB
stopped. Next: fix runtime and R1–R3, rerun tests, review corrections, then commit.


## Current state — 2026-11-26 (English from here on for new entries)

VS-01 foundation slice is implemented and tested on Windows, **uncommitted and
awaiting review**; it is not complete. Read [README.md](README.md) for setup
and commands, then [docs/sessions/2026-11-26-01.md](docs/sessions/2026-11-26-01.md)
for what was built, test results, what was NOT RUN and the limitations.
Statuses are in the first table of [BACKLOG.md](BACKLOG.md); new proposals are
ADR-010 to ADR-013 at the end of [DECISIONS.md](DECISIONS.md).

Corrections to earlier notes below: a Git repository now exists (base commit
`e9802df`). Docker Desktop was absent on 2026-11-26 (uninstalled 2026-09-30);
the owner installed 4.100.1 on 2026-11-27 and the Compose database path was
then run and tested. Two engines work: portable PostgreSQL binaries inside this
folder (current default) and Docker Compose. Which one the server uses is an
open owner decision.

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

## Última propuesta — servidor en PC del propietario

El propietario propone centralizar el piloto en su PC y dar acceso web a la socia. Recomendación favorable, registrada en ADR-008 de DECISIONS.md: replantear instalación Mac completa como aplazada, conservar pruebas de navegador Mac y destino Linux. No ejecutar todavía el plan anterior de dos instalaciones sin incorporar esta revisión. Claude Code OAuth elegido; Apify existente con presupuesto tentativo 20 USD/mes. Docker Desktop encontrado en menú Inicio; motor/CLI aún sin verificar. Ver docs/sessions/2026-11-25-02.md.

## Estado vigente — 2026-11-25

Handoff inicial leído íntegramente e inventario realizado. El propietario confirma aprobación completa del alcance por la socia; su skill de edición sigue pendiente. Ambos usan Claude con un plan declarado de 100 USD, sin identificar modalidad exacta. Mac sin modelo/versión conocidos: diseñar Intel y Apple Silicon, verificar requisitos y probar equipos reales; no prometer cualquier hardware sin límite.

No hay aplicación ni repositorio Git inicializado. Docker no detectado; Codex CLI autenticado con ChatGPT, Claude CLI instalado sin login detectado. No hay pruebas de ejecución Mac/Linux. No se inició implementación: primero se presenta el plan solicitado.

Tras los seis documentos originales, leer [plan técnico](IMPLEMENTATION_PLAN.md), [backlog](BACKLOG.md), [inventario e investigación](ENVIRONMENT_AND_RESEARCH.md), [contratos preliminares](CONTRACTS_DRAFT.md), [protocolo entre sesiones](SESSION_PROTOCOL.md) y [última sesión](docs/sessions/2026-11-25-01.md). Los estados actuales prevalecen sobre supuestos históricos del prompt inicial reproducido abajo. Próximo paso: revisar F0-03 y resolver dependencias para VS-01; no volver a preguntar si la socia aprobó el alcance.

## Handoff original (contexto histórico)

Abre la carpeta GlowLabs del Escritorio como workspace autorizado en Codex. Copia estos seis archivos a su raíz. Prompt inicial sugerido:

> Lee AGENTS.md y todos los documentos del proyecto GlowLabs. Inspecciona el workspace y el entorno Windows, diseñando también para macOS y Linux sin cambios destructivos. Consolida un plan técnico ejecutable, inventario, contratos, esquema de datos, ADRs y backlog con criterios de aceptación. Comprueba si existe la skill de edición de mi socia. No asumas que la propuesta funcional está aprobada; pregúntame por ese estado antes de implementar funcionalidades. Verifica las integraciones y licencias pendientes. Propón el primer vertical slice y explícame los blockers. Mantén estos documentos actualizados para que futuras sesiones puedan continuar sin perder contexto.

El propietario desarrolla en Windows 11, Ryzen 9 9900X, 32 GB RAM, RTX 5060 8 GB, SSD NVMe; Docker, Node, Python y Rust disponibles según información previa (verificar versiones). La socia usa Mac y podrá ejecutar una instalación local completa para pruebas o acceder por navegador a una instancia compartida. El desarrollo comienza en el PC del propietario; producción futura en Linux. La carpeta puede estar vacía; no se presupone código existente. Este paquete es un handoff documental, no una aplicación implementada.

## Requisito prioritario actualizado
Diseñar desde el inicio para ejecución completa en Windows 11 y macOS, no solo acceso desde navegador. Preparar Linux futuro. Inspeccionar el host actual, solicitar datos del Mac cuando sean necesarios, definir matriz de pruebas, scripts portables y adaptadores de CLI por host. No asumir acceso al Mac ni declarar pruebas no ejecutadas.
