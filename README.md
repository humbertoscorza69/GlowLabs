# GlowLabs

Web platform for a marketing agency (Instagram/Reels first). This repository
currently contains the **VS-01 foundation slice**: login, tenant isolation,
brands and their goals, one durable deterministic job (`brand_snapshot`), audit
and usage records, internal budgets with reservations, tenant-isolated file
storage with export/restore, and a minimal English/Spanish web interface.
VS-01 is implemented and tested on Windows but **not complete**: review is
pending and real Safari has not been tested (see `BACKLOG.md`).

Scope, product decisions and history live in the planning documents
(`START_HERE.md`, `MASTER_SPEC.md`, `DECISIONS.md`, `BACKLOG.md`). The latest
state of the work is in `docs/sessions/`.

The server is the owner's Windows 11 PC. Other users reach it through a
browser with their own login. Nothing in this slice exposes a service beyond
loopback; remote access is a later, separately authorized step.

## Layout

```text
apps/web/            Next.js + TypeScript interface (EN/ES)
services/backend/    FastAPI API + job worker (one Python project, two processes)
  src/glowlabs/api      HTTP routes, auth, CSRF, tenant context
  src/glowlabs/jobs     PostgreSQL job queue (leases, fencing, idempotency)
  src/glowlabs/worker   worker loop, child-process runner, Windows Job Object
  src/glowlabs/domain   permissions, goal rules, deterministic snapshot generator
  src/glowlabs/budgets  budget reservations and the metered-operation runner
  src/glowlabs/storage  local asset store, content checks, export/restore, cleanup
  migrations/           Alembic migrations (explicit SQL, RLS policies)
contracts/           OpenAPI contract generated from the backend (committed)
infra/compose/       Docker Compose for PostgreSQL (optional engine, see below)
scripts/             PowerShell lifecycle scripts
tests/backend/       pytest suite (real PostgreSQL)
docs/sessions/       session handoffs
```

## Requirements

| Tool | Tested version | Notes |
| --- | --- | --- |
| Windows 11 x64 | 10.0.26200 | Windows PowerShell 5.1 is enough |
| Node.js | 24.14.1 | Next.js 16 needs >= 20.9 |
| pnpm | 12.8.1 | |
| uv | 0.11.x | installs Python 3.12.13 into `.local\python` and manages the project `.venv` |
| Git | 2.53 | |
| PostgreSQL | 17.12 | portable binaries (default) or Docker |

Python dependencies are isolated in `services/backend/.venv` and locked in
`uv.lock`; Node dependencies are locked in `apps/web/pnpm-lock.yaml`. The
scripts never use a Python found on `PATH` (on this machine that is the Hermes
agent's environment) and ignore the `uv` copy bundled with Hermes.

## First-time setup

Run from the repository root in PowerShell. If script execution is blocked, use
`powershell -ExecutionPolicy Bypass -File scripts\<name>.ps1`.

```powershell
scripts\doctor.ps1            # read-only diagnostics; changes nothing
scripts\get-postgres.ps1      # once: download portable PostgreSQL into .local\ (about 370 MB)
scripts\bootstrap.ps1         # .env with generated passwords, dependencies, database directory
scripts\start.ps1 -Migrate -Seed
```

Then open <http://127.0.0.1:3100>.

`-Seed` loads synthetic fixtures: two organizations that must never see each
other's data.

| Organization | User | Role |
| --- | --- | --- |
| Aurora Studio | `owner@aurora.test` | owner |
| Aurora Studio | `editor@aurora.test` | editor |
| Aurora Studio | `viewer@aurora.test` | viewer |
| Boreal Media | `owner@boreal.test` | owner |

All fixture users share one generated password, stored only in your local
`.env`. Show it with:

```powershell
(Select-String GLOWLABS_SEED_PASSWORD .env).Line
```

## Daily use

```powershell
scripts\start.ps1             # database, API, worker, web (background processes)
scripts\stop.ps1              # stop everything, including the database
scripts\stop.ps1 -KeepDatabase
scripts\start.ps1 -Dev        # Next.js dev server instead of the production build
scripts\start.ps1 -Rebuild    # rebuild the web app after changing apps\web
scripts\migrate.ps1           # provision roles + apply migrations
scripts\seed.ps1              # reload fixtures (idempotent)
scripts\contract.ps1          # regenerate the API contract and the web client's types
```

### The code and the database schema must match

`start.ps1` checks, before it starts anything, that the selected database is
at the schema revision this code needs. The API and the worker make the same
check themselves when they start, so they cannot run against a schema they do
not understand. The check only reads the revision, as the restricted
application role; **it never migrates or seeds**. Migrations stay an explicit
step (`scripts\migrate.ps1`, or `scripts\start.ps1 -Migrate`).

```powershell
services\backend\.venv\Scripts\python.exe -m glowlabs.db.schema_check
scripts\doctor.ps1            # includes the same check when the database is running
```

| Result (exit code) | Meaning | What to do |
| --- | --- | --- |
| `compatible` (0) | database is at the newest revision of this code | nothing |
| `outdated` (3) | an older revision, or a database the application role cannot read the revision from (older than `0009`, or never migrated) | `scripts\stop.ps1 -KeepDatabase`, `scripts\backup.ps1`, `scripts\migrate.ps1`, `scripts\start.ps1` |
| `unexpected` (4) | a revision this code does not know (the database was migrated by newer or other code), or more than one revision row | do **not** migrate; run the code version that matches the database, or restore a backup into a new database (`scripts\restore.ps1`) and set `GLOWLABS_DB_NAME` |
| `unavailable` (5) | no answer from the database | `scripts\db.ps1 start`; check `GLOWLABS_DB_ENGINE`, host, port and name in `.env` |

The two engines keep separate data: the check looks at the engine and
database that `.env` selects (`GLOWLABS_DB_ENGINE`, `GLOWLABS_DB_NAME`). After
switching engines, check again.

| Service | Address | Log |
| --- | --- | --- |
| Web | `http://127.0.0.1:3100` | `.run\logs\web.log` |
| API | `http://127.0.0.1:8100` (docs at `/api/docs`) | `.run\logs\api.err.log` |
| Worker | no port | `.run\logs\worker.err.log` |
| PostgreSQL | `127.0.0.1:55432` | `.run\logs\postgres.log` |

Every service binds to `127.0.0.1` only. The API refuses to start with a
non-loopback host, and the scripts refuse non-loopback settings. Ports are
configurable in `.env`.

To watch progress and cancel a job in the browser, slow the job down: set
`GLOWLABS_SNAPSHOT_STEP_DELAY_MS=4000` in `.env` and restart.

## Configuration

`.env.example` documents every setting and contains no secrets.
`scripts\bootstrap.ps1` copies it to `.env` (gitignored) and replaces each
`CHANGE_ME` with a random value. Nothing is stored machine-wide.

## Database

Two interchangeable engines, selected by `GLOWLABS_DB_ENGINE` in `.env`:

- `portable` (default): the official EnterpriseDB Windows binaries, unpacked in
  `.local\pgsql`, data in `.local\pgdata`. No installer, no admin rights, no
  Windows service. `get-postgres.ps1` pins the version and SHA-256 and checks
  the code signature.
- `docker`: `infra\compose\compose.yaml`, image pinned by digest. Tested with
  Docker Desktop 4.100.1 (Engine 29.9.3, Compose v5.7.1). Docker Desktop must
  be running. Set `GLOWLABS_DB_ENGINE=docker`, then `scripts\db.ps1 start` and
  `scripts\migrate.ps1` (or `scripts\start.ps1 -Migrate -Seed`).

Migrations are the same for both engines and always run from the host. The two
engines use the same port and keep **separate data**: run one at a time, and
move data between them with `backup.ps1` / `restore.ps1`.

### Roles

| Role | Used by | Rights |
| --- | --- | --- |
| cluster superuser | `glowlabs.db.provision` only | creates roles and databases |
| `glowlabs_migrator` | migrations, fixture seeder, backup | owns the schema |
| `glowlabs_app` | API | no superuser, no `BYPASSRLS`, owns nothing |
| `glowlabs_worker` | worker | same restrictions; may call `claim_next_job` |

## How isolation works

1. **Session**: opaque random token in an `HttpOnly`, `SameSite=Lax` cookie;
   only its SHA-256 is stored. Logout revokes it server-side. State-changing
   requests need the per-session CSRF token and an allowed `Origin`.
2. **Membership**: the organization comes from the URL and is checked against
   the user's memberships on every request. A non-member gets the same 404 as
   for an organization that does not exist. Request bodies cannot carry an
   `organization_id` (unknown fields are rejected).
3. **Role**: a permission matrix (`domain/permissions.py`) checked server-side.
4. **Row level security**: every tenant table has a policy on
   `organization_id = current tenant`. The tenant is a transaction-local
   setting, so it cannot leak between pooled connections; with no tenant set, a
   query returns no rows.
5. **Composite foreign keys**: `(organization_id, brand_id)` and
   `(organization_id, job_id)`, so a row cannot reference another tenant's row
   even for a role that bypasses RLS.

## How jobs work

`POST /api/v1/orgs/{org}/jobs` with an `Idempotency-Key` header creates one job
per key (same key again returns the same job; same key with a different request
is a 409).

The worker claims a job with a lease and a **fencing token**, runs the handler
in a **child process**, renews the lease from a heartbeat thread and commits
the outcome only if it still holds the token. Consequences:

- Jobs live in PostgreSQL, so they survive restarts.
- If a worker dies, its lease expires and another worker takes the job (at most
  `max_attempts` times, then `dead_letter`).
- A worker that lost ownership cannot write anything, however late it wakes up.
  Ownership ends when the lease expires, even if no other worker has taken the
  job yet; the check uses database time, taken after locking the job row.
- Once a cancellation is stored, the attempt can only end as cancelled, even if
  the handler fails, times out or the worker shuts down at the same moment.
- An attempt whose worker disappeared gets a usage record marked `abandoned`,
  with every measurement unknown (`NULL` plus a reason), never an estimate.
- Cancelling a running job kills the handler's whole process tree (Windows Job
  Object). If the worker itself dies, Windows kills the handler too.
- Failed attempts retry with exponential back-off, bounded by `max_attempts`.

The `brand_snapshot` result is deterministic (same brand data, same bytes) and
carries `schema_version` and `generator_version`. No AI is involved.

## Members, invitations and passwords

Owners and administrators manage the members of their organization on the
**Members** page: change a role, revoke or restore access, and invite people.
An invitation is a single-use link that expires (72 hours by default), shown
once for the administrator to deliver personally: the application never sends
e-mail and has no public registration. A person without an account chooses
their own password when accepting; a person who already has an account must
sign in to accept, and their password is never changed by an invitation.
Every user can change their own password on the **Account** page; doing so
signs them out everywhere.

- An owner manages everyone. An administrator manages editors, reviewers and
  viewers only. An organization always keeps at least one active owner.
- Revoking a membership takes effect on the member's next request, also in
  sessions that are already open. Nothing is deleted.
- Not built: password recovery, administrator password reset, e-mail.

Rules, enforcement, audit events and rollback:
[docs/accounts.md](docs/accounts.md). The role and invitation policies are a
proposal (ADR-023) awaiting the owner's decision.

## Goals

A brand has goals: a metric, where the number comes from, a baseline and a
target with a unit, and a timeframe. They are managed on the brand page and
under `/api/v1/orgs/{org}/brands/{brand}/goals`.

- An unknown baseline is stored as empty plus a reason, never as zero.
- Leads, conversions and revenue need a source that records them (web
  analytics, CRM, store, ads, manual entry). A sales or leads goal needs such a
  metric. Sales are never inferred from likes.
- Edits carry the version the user last saw; a concurrent change is refused
  with "someone else changed this" instead of being overwritten.
- Archived goals are kept, hidden from the default list and can no longer change.

Goals are not part of the `brand_snapshot` result; that contract
(`brand_snapshot.v1`) is unchanged.

## Budgets and reservations

Internal spending limits for services that charge per use. Not customer
billing. The rules are in [docs/budgets.md](docs/budgets.md); in short:

- a budget is a limit per organization, category, optional provider and
  calendar month, in one currency;
- an operation reserves an **estimate** before it runs and is refused if that
  would exceed the limit; afterwards the **actual charge** is recorded, or the
  reservation is released;
- estimates and actual charges are separate columns and are never added
  together as money spent;
- if the outcome is unknown after the request was sent, the reservation stays
  held as "needs reconciliation" until an owner or admin records what happened.
  An unknown charge is never treated as zero;
- a provider only ever sees an identity that belongs to one reservation of
  one organization, and an operation key cannot be reused for a different
  request;
- work covered by a fixed subscription or done on this computer does not use a
  budget.

Owners and admins see the Budgets page. No real metered provider is connected
yet: the lifecycle is exercised by tests with a fake provider.

## Files

Each brand has files (images, video, audio, PDF, plain text). Uploads are
stored unchanged under `GLOWLABS_STORAGE_ROOT` (default `.local\storage`,
gitignored, never inside `apps\`), in a path made only of the organization and
file IDs. The file name is kept as a label.

- The type is detected from the content; a file whose content does not match
  its name or declared type is refused, as is anything not on the allow-list.
- The size limit is `GLOWLABS_UPLOAD_MAX_BYTES` (default 200 MiB). Uploads are
  streamed to disk, not held in memory.
- The web server limits every request body before the API sees it. Which
  limit applies depends on the endpoint, not on the declared content type:
  the upload limit for a file upload, `GLOWLABS_PROXY_JSON_MAX_BYTES`
  (default 1 MiB) for everything else. A declared size over the limit is
  refused at once (413); the bytes actually received are counted too, so a
  missing or false size cannot get around it. If the API stays silent for
  `GLOWLABS_PROXY_TIMEOUT_MS` (default 2 minutes) the answer is 504.
- Stored files are read-only and cannot be changed or deleted through the
  application. Downloads need a session and membership every time and are
  always saved as a download, never opened by the browser.
- Two organizations uploading the same bytes get two independent files.

If an upload is interrupted, nothing becomes visible. Leftovers can be listed
and set aside with:

```powershell
services\backend\.venv\Scripts\python.exe -m glowlabs.storage.cleanup          # report only
services\backend\.venv\Scripts\python.exe -m glowlabs.storage.cleanup --apply  # delete partial uploads, quarantine files without a record
```

### Usage and cost records

Each attempt writes one append-only usage event. Measured: wall-clock duration,
CPU time of the whole process tree and peak committed memory of its largest
process (Windows Job Object accounting). Not measured or not applicable is
`NULL` with a reason, enforced by database constraints: tokens are
`no_ai_invocation`, cost is `local_compute_not_metered`. Nothing is estimated
and no subscription is treated as a per-call invoice.

## Languages

English is the default. The EN/ES selector is in the top navigation; the choice
is stored in the `glowlabs_locale` cookie (one year), so the server renders the
chosen language on the next visit. UI strings live in
`apps/web/src/i18n/messages/{en,es}.json`. The API returns stable error and
validation codes that the UI translates. Dates, numbers, durations and
currencies use `Intl` with the selected language. User-created content (brand
names, descriptions) is never translated automatically.

To add a string: add the key to both JSON files (`pnpm test:unit` fails if they
differ) and use `t("section.key")`.

## Demo and upgrade runbooks

- [docs/demo-vs01.md](docs/demo-vs01.md): `scripts\demo.ps1` runs the
  foundation demo on an isolated stack with synthetic fixtures and prints one
  PASS line per step; `-KeepRunning` leaves it up to click through.
- [docs/upgrade-0011.md](docs/upgrade-0011.md): how to back up, upgrade and
  verify the application database when the code needs a newer schema.
- [docs/providers.md](docs/providers.md): the offline AI provider slice. The
  only provider is a built-in deterministic fake; nothing is called or paid.
- [docs/goals.md](docs/goals.md): units per metric, baseline and target, and
  how a bookings goal is expressed.
- [docs/examples/synthetic-brief-v1.md](docs/examples/synthetic-brief-v1.md):
  a synthetic example of evidence turned into a brief, for review.

## Tests

```powershell
scripts\db.ps1 start
scripts\test.ps1                    # backend (pytest) + web typecheck + unit tests
scripts\stop.ps1 -KeepDatabase      # the browser tests need the application stopped
scripts\e2e.ps1                     # browser tests in installed Edge and Chrome
scripts\e2e.ps1 -Engine docker      # the same, on the Docker Compose database
scripts\e2e.ps1 -Isolated           # next to a running application or demo (own ports and build)
```

Backend tests create and drop their own databases (`glowlabs_test*`) and use a
temporary storage directory; they never touch the application database or
files. `e2e.ps1` starts its own stack on a disposable database (`glowlabs_e2e`; `glowlabs_e2e_isolated` with `-Isolated`)
and storage directory (`.run\e2e-storage`), without editing `.env`, and stops
it afterwards. `scripts\test.ps1 -Suite e2e` still exists: it runs the browser
tests against whatever stack is running and writes into its database.

The suites also check that `contracts\openapi.json` and the generated web
types match the code. After changing an API model run `scripts\contract.ps1`
and commit the result.

### Browser compatibility

Automated: Microsoft Edge and Google Chrome on Windows (real installed
browsers, through Playwright channels).

**Safari: not tested.** It needs an actual Mac; Playwright's WebKit build is not
Safari and is deliberately not used as a substitute. When a Mac is available
and remote access has been authorized, run
[docs/acceptance/safari-checklist.md](docs/acceptance/safari-checklist.md)
(it replaces the earlier list in `docs/sessions/2026-11-26-01.md`). The other
open acceptance checks are in
[docs/acceptance/vs01-remaining.md](docs/acceptance/vs01-remaining.md).

## Backup and restore

```powershell
scripts\backup.ps1
scripts\restore.ps1 -BackupFile backups\<file>.dump -TargetDatabase glowlabs_restored
```

These two cover the **database only**. To include the files, use the export:

```powershell
scripts\export.ps1
scripts\export.ps1 -Verify backups\glowlabs-export-<stamp>
scripts\restore-export.ps1 -ExportDirectory backups\glowlabs-export-<stamp> `
    -TargetDatabase glowlabs_restored -TargetStorage .local\storage-restored
```

An export is a directory with the database dump, every file and a manifest
with checksums (format `glowlabs.export`, version 1). The dump and the file
list come from one database snapshot. Restoring checks the whole export first
and refuses a corrupt or incomplete one; it needs a database name that does
not exist and an empty directory that is not the application's storage, so it
cannot overwrite live data. Afterwards it checks every file record of the
restored database against the restored files. To use the restored copy, set
`GLOWLABS_DB_NAME` and `GLOWLABS_STORAGE_ROOT` in `.env` and restart.

`backup.ps1` writes a `pg_dump` custom-format file plus a SHA-256 manifest to
`backups\` (gitignored). `restore.ps1` verifies the checksum, refuses to
overwrite an existing database, restores into a new one in a single
transaction and prints row counts. Policies and grants are part of the dump.
Role passwords and `.env` are not: on another machine, run `bootstrap.ps1`
first so the roles exist. Keep copies of backups on a different disk.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `running scripts is disabled on this system` | Use `powershell -ExecutionPolicy Bypass -File scripts\start.ps1` (per-process; no machine setting changed). |
| PostgreSQL does not start and `.run\logs\postgres.log` says `could not bind IPv4 address "127.0.0.1": Permission denied` | Windows has reserved the port (`netsh interface ipv4 show excludedportrange protocol=tcp` lists the ranges; they can change after a restart or a Windows update). Choose a port outside them: set `GLOWLABS_DB_PORT` in `.env`, or for one run only `$env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_PORT=65432'`. The scripts pass the port to PostgreSQL, so nothing else needs editing. |
| `Port NNNN ... already in use` | Another program holds the port. Change `GLOWLABS_*_PORT` in `.env`, or stop the other program. |
| `PostgreSQL failed to start` | Read `.run\logs\postgres.log`. After a crash or forced shutdown, run `scripts\db.ps1 stop` then `start`. |
| Database connections fail with "server closed the connection unexpectedly" | The server was started from a console that was then killed. `scripts\db.ps1 stop`, then `start`. |
| Web shows "The GlowLabs API is not reachable" | API is down: check `.run\logs\api.err.log`, then `scripts\start.ps1`. |
| Upload answers "not accepted" for a valid-looking file | The content, the extension and the declared type must agree, and the type must be on the allow-list (see Files). |
| `Schema check: outdated` / "The database schema does not match this code" at start | The code is newer than the database. `scripts\backup.ps1`, then `scripts\migrate.ps1` (or `scripts\start.ps1 -Migrate`). See "The code and the database schema must match". |
| `Schema check: unexpected` | The database was migrated by newer or different code. Do not migrate; use the matching code version or a restored backup. |
| API or worker exits at once with code 3, 4 or 5 | Same schema check, made by the process itself: read `.run\logs\api.err.log` / `worker.err.log`. |
| Login says too many attempts | Five failures per e-mail in five minutes are blocked. Wait, or restart the API (the counter is in memory). |
| Web changes not visible | The production build is cached: `scripts\start.ps1 -Rebuild` (after `stop.ps1`), or use `-Dev`. |
| `No Python at '...\AppData\Roaming\uv\python\...'` | The venv points to an interpreter another program installed in its own private copy of `%APPDATA%` (packaged desktop apps get one). Run `scripts\bootstrap.ps1`: it installs Python into `.local\python` and rebuilds the venv from the lockfile. `scripts\doctor.ps1` detects this. |
| `Portable PostgreSQL cannot run from a folder whose path has characters outside ASCII` | PostgreSQL on Windows cannot initialize a database under a path with accents or other non-ASCII letters. Move the GlowLabs folder to a path with plain letters (spaces are fine), or use the Docker engine. |
| `The system cannot find the path specified` during `pnpm install`, or files that cannot be deleted | The folder path is too long for Windows (dependencies nest deeply). Keep the GlowLabs folder path short, under about 100 characters. |
| `uv not found` | Install uv for your user (<https://docs.astral.sh/uv/>). The Hermes copy is ignored on purpose. |
| `failed to connect to the docker API at npipe:////./pipe/docker_engine` | Docker Desktop is installed but not running. Start it and wait for "Engine running". |
| `docker` not recognized in a terminal opened before installing Docker Desktop | That terminal has an old `PATH`. The scripts find Docker anyway; open a new terminal to use `docker` by hand. |
| A job stays "Running" after the worker was killed | Expected until its lease expires (`GLOWLABS_WORKER_LEASE_SECONDS`); then a worker picks it up again. |

## Not in this slice

Editing engine, manual editor, AI providers, Apify, Meta, customer billing,
transcoding or any processing of uploaded media, password recovery, e-mail,
remote access. See `BACKLOG.md`.
