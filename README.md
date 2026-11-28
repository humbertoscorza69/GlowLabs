# GlowLabs

Web platform for a marketing agency (Instagram/Reels first). This repository
currently contains the **VS-01 foundation slice**: login, tenant isolation,
brands, one durable deterministic job (`brand_snapshot`), audit and usage
records, and a minimal English/Spanish web interface.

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
  src/glowlabs/domain   permissions, deterministic snapshot generator
  migrations/           Alembic migrations (explicit SQL, RLS policies)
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
```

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

## Tests

```powershell
scripts\db.ps1 start
scripts\test.ps1                    # backend (pytest) + web typecheck + i18n catalogs
scripts\start.ps1 -Migrate -Seed
scripts\test.ps1 -Suite e2e         # browser tests in installed Edge and Chrome
```

Backend tests create and drop their own databases (`glowlabs_test*`) and never
touch the application database. Browser tests run against the running stack and
do write jobs into the application database.

### Browser compatibility

Automated: Microsoft Edge and Google Chrome on Windows (real installed
browsers, through Playwright channels).

**Safari: not tested.** It needs an actual Mac; Playwright's WebKit build is not
Safari and is deliberately not used as a substitute. When a Mac is available
and remote access has been authorized, repeat the manual checklist in
`docs/sessions/2026-11-26-01.md`.

## Backup and restore

```powershell
scripts\backup.ps1
scripts\restore.ps1 -BackupFile backups\<file>.dump -TargetDatabase glowlabs_restored
```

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
| `Port NNNN ... already in use` | Another program holds the port. Change `GLOWLABS_*_PORT` in `.env`, or stop the other program. |
| `PostgreSQL failed to start` | Read `.run\logs\postgres.log`. After a crash or forced shutdown, run `scripts\db.ps1 stop` then `start`. |
| Database connections fail with "server closed the connection unexpectedly" | The server was started from a console that was then killed. `scripts\db.ps1 stop`, then `start`. |
| Web shows "The GlowLabs API is not reachable" | API is down: check `.run\logs\api.err.log`, then `scripts\start.ps1`. |
| Login says too many attempts | Five failures per e-mail in five minutes are blocked. Wait, or restart the API (the counter is in memory). |
| Web changes not visible | The production build is cached: `scripts\start.ps1 -Rebuild` (after `stop.ps1`), or use `-Dev`. |
| `No Python at '...\AppData\Roaming\uv\python\...'` | The venv points to an interpreter another program installed in its own private copy of `%APPDATA%` (packaged desktop apps get one). Run `scripts\bootstrap.ps1`: it installs Python into `.local\python` and rebuilds the venv from the lockfile. `scripts\doctor.ps1` detects this. |
| `uv not found` | Install uv for your user (<https://docs.astral.sh/uv/>). The Hermes copy is ignored on purpose. |
| `failed to connect to the docker API at npipe:////./pipe/docker_engine` | Docker Desktop is installed but not running. Start it and wait for "Engine running". |
| `docker` not recognized in a terminal opened before installing Docker Desktop | That terminal has an old `PATH`. The scripts find Docker anyway; open a new terminal to use `docker` by hand. |
| A job stays "Running" after the worker was killed | Expected until its lease expires (`GLOWLABS_WORKER_LEASE_SECONDS`); then a worker picks it up again. |

## Not in this slice

Editing engine, manual editor, AI providers, Apify, Meta, billing, asset
storage, goals, budgets, remote access. See `BACKLOG.md`.
