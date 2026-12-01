# VS-01: what is still open

Written 2026-12-01 (session 06). VS-01 is **not accepted**. This page lists
every remaining item, who can close it, and the exact steps. Nothing here
was executed in the session that wrote it unless the table says so.

## Summary

| # | Item | State | Needs |
| --- | --- | --- | --- |
| 1 | Real Safari on the partner's Mac | **NOT RUN** | a Mac, and an access path the owner authorized |
| 2 | Installation on a clean Windows machine | **NOT RUN** | a Windows machine (or VM) without the tools installed |
| 3 | Restore on a second machine | **NOT RUN** | a second machine with GlowLabs installed (item 2 gives one) |
| 4 | Start after a reboot | **NOT RUN** | the owner restarting the PC |
| 5 | Application databases at the code's revision | pending owner | authorization; [upgrade-0011.md](../upgrade-0011.md) |
| 6 | Permanent database port | pending owner | a decision; Windows reserves 55432 on this PC |
| 7 | Open product and policy decisions | pending owner | ADR-010, ADR-014, ADR-015, ADR-023 |
| 8 | Independent review of the latest implementer work | pending Codex | — |

## What has been shown already, and what it does not prove

| Evidence collected | Where | Does **not** prove |
| --- | --- | --- |
| Edge and Chrome, 28 journeys each, on portable PostgreSQL and on Docker Compose | sessions 2026-12-01-02 to -04 | Safari. Playwright's WebKit is not Safari and was not used |
| A **second checkout on this same PC**, in a path with spaces: bootstrap, start, smoke test, backup, restore | session 2026-12-01-02 | a clean machine: git, Node, pnpm and uv were already installed, PostgreSQL binaries were copied instead of downloaded, and Windows was already configured |
| Export and restore of database plus files into a **new database and folder on this PC**, with hashes, tenant isolation and a working application afterwards, on both engines | session 2026-12-01-02 | a second machine: same disk, same roles, same `.env` |
| Stop and start of all services with data, files, sessions and jobs intact, on both engines | session 2026-12-01-02 | a reboot: Windows was never restarted; nothing starts by itself |
| The 13-step demo, on both engines; independently verified by Codex | sessions 2026-12-01-04, -05 | acceptance by the partner |
| `0008` to `0011` upgrade on disposable databases, both engines | session 2026-12-01-04 | the upgrade of the application databases, which has not been done |

## Access prerequisites for item 1

State of the system: the web (3100), the API (8100) and the database listen
on `127.0.0.1` only. The scripts refuse any other bind address. No tunnel,
VPN, port forwarding or firewall rule has been configured by any session,
and none is authorized. **There is therefore no existing authorized path
from the Mac to the server**, and item 1 cannot run yet.

What the owner has to decide and authorize first (backlog item F6-02; the
proposed options are in DECISIONS.md under ADR-009; it is a decision, not a
technical formality):

1. The access method: a private VPN between the two computers, or an
   authenticated HTTPS tunnel. Provider, account and terms are the owner's
   choice and must be verified against their official documentation.
2. That only the **web** address is reachable through it. The API and the
   database stay on loopback; the web proxies to the API.
3. HTTPS end to end to the browser, and then `GLOWLABS_COOKIE_SECURE=true`
   and the public address added to `GLOWLABS_ALLOWED_ORIGINS`.
4. Before real client data is reachable remotely: attempt limits that
   survive a restart and cover the invitation endpoints (noted in ADR-023),
   and a review of the session lifetime.

For the Safari test alone, with synthetic data on the demo stack, points 1
to 3 are the minimum. A development session may prepare the configuration
once the owner names the method; it must not choose or enable one itself.

Alternative that needs no remote access: none. A Mac on the same local
network would still need the web to listen beyond loopback, which is the
same decision.

Checklist to run once access exists: [safari-checklist.md](safari-checklist.md).

## Item 2 — installation on a clean Windows machine

Purpose: prove that `README.md` "First-time setup" is sufficient on a
machine that has never seen the project. Use a spare PC or a fresh Windows
11 virtual machine. **Not on the owner's server PC.** Record every step that
needed something the README did not say.

Prerequisites to install by hand, as the README lists them (versions in the
README table): Git, Node.js, pnpm, uv. Docker is optional.

```powershell
git clone https://github.com/humbertoscorza69/GlowLabs.git
```
```powershell
cd GlowLabs
```
```powershell
git checkout work/foundation-completion-2026-11-28
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\doctor.ps1
```

Expected: FAIL lines for the Python environment, web dependencies, `.env`
and portable PostgreSQL, each naming the script to run. Then:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\get-postgres.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\doctor.ps1
```

Expected: all required checks pass, except "Database schema: not checked"
while the database is stopped. If the database port is reported as reserved
by Windows, choose another `GLOWLABS_DB_PORT` in that machine's `.env`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```

Expected: `DEMO PASSED: 13 steps.` Then the suites:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```

Evidence to keep: Windows edition and build, the versions `doctor.ps1`
prints, the full output of each command, the time each took, the folder
path used (keep it short and without accents: see README troubleshooting).
Pass = no step needed knowledge that is not in the README.

## Item 3 — restore on a second machine

Purpose: prove that an export taken on the server can be brought back
somewhere else. Needs the machine from item 2 (GlowLabs installed, its own
`.env`, database running).

On the server, with **disposable data**, not the application database: run
`scripts\demo.ps1 -KeepRunning`, then in a new PowerShell window in the
repository root point the tools at the demo's database and files (add
`;GLOWLABS_DB_PORT=65432` or `;GLOWLABS_DB_ENGINE=docker` inside the quotes
if the demo runs with them; the demo's stop line shows both values):

```powershell
$env:GLOWLABS_TEST_OVERRIDES = "GLOWLABS_DB_NAME=glowlabs_demo;GLOWLABS_STORAGE_ROOT=$PWD\.run\demo-storage"
```
```powershell
scripts\export.ps1 -OutputDirectory backups\glowlabs-export-for-second-machine
```
```powershell
scripts\export.ps1 -Verify backups\glowlabs-export-for-second-machine
```

Expected: "Export written", a schema revision, the number of files (the demo
uploads one), then "Export is complete and intact". Close that window
afterwards (the setting lives only in it) and stop the demo with its printed
line.

Copy that folder to the second machine by a private means (it contains the
synthetic database and files; an export never contains passwords or `.env`).
On the second machine:

```powershell
scripts\db.ps1 start
```
```powershell
scripts\export.ps1 -Verify <copied folder>
```
```powershell
scripts\restore-export.ps1 -ExportDirectory <copied folder> -TargetDatabase glowlabs_restored -TargetStorage .local\storage-restored
```

Expected: "Export is complete and intact", then "Restored into database
'glowlabs_restored'" and "Verified N asset(s) against the restored
database". To see it working, point that machine's `.env` at the copy
(`GLOWLABS_DB_NAME=glowlabs_restored`, `GLOWLABS_STORAGE_ROOT` to the
restored folder), `scripts\start.ps1`, sign in as a fixture user with the
**server's** fixture password (the password hashes travel with the data),
open a brand and download a file.

Evidence: both `-Verify` outputs, the restore output, a screenshot of the
restored brand page. Pass = same assets and hashes, login works, the other
tenant still sees nothing.

Doing this with real application data is a separate decision: it moves
client data to another machine.

## Item 4 — start after a reboot

Purpose: confirm that after Windows restarts, the documented commands bring
everything back with data intact. **Nothing starts automatically; that is
the current design.** No session has rebooted the PC or changed any
autostart setting, and none should without the owner doing it.

Before restarting (owner), with the application or the demo running, note
one thing you can recognize later (a brand you created, a finished job).
Stop cleanly:

```powershell
scripts\stop.ps1
```

Restart Windows. Then, from the repository root:

```powershell
scripts\doctor.ps1
```

Read two lines: "Database port" (Windows may have changed its reserved
ranges during the restart; if the port is now reserved, follow the message)
and "Docker Engine" (only matters for the Compose engine; Docker Desktop may
need to be opened by hand).

```powershell
scripts\start.ps1
```

Expected: `Schema check: compatible`, three services started, sign-in works,
the thing you noted is there.

Evidence: the two `doctor.ps1` outputs (before and after), the `start.ps1`
output, whether the reserved ranges changed
(`netsh interface ipv4 show excludedportrange protocol=tcp` before and
after). Pass = started with the documented commands only, data intact.

If you run this before item 5, use the demo instead of `start.ps1` (the
application databases are at `0008` and `start.ps1` refuses them):
`scripts\demo.ps1 -KeepRunning` before, the printed stop line, restart,
`scripts\demo.ps1 -KeepRunning` again. Note that the demo rebuilds its
database on every run, so this variant shows that the stack starts after a
reboot, not that data survives one.

## Items 5 to 7 — owner decisions

- **Upgrade to `0011`**: [upgrade-0011.md](../upgrade-0011.md). Not done; not
  authorized yet.
- **Database port**: keep `55432` and use the per-window override while
  Windows reserves it, or set another port in `.env` once. Either works;
  the second is simpler day to day. Changing `.env` is the owner's action.
- **ADR-010** database engine for the server; **ADR-014** budget policies;
  **ADR-015** storage quota and retention; **ADR-023** who manages whom,
  invitation lifetime, password rules.
