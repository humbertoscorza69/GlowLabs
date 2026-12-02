# Upgrading the application databases (from revision 0008)

For the owner. Status on 2026-12-02: both application databases (portable
PostgreSQL and Docker Compose, each with its own separate data) are at
revision `0008`. The code now needs `0013` (it needed `0011` when this page
was first written; the file keeps its name). `scripts\start.ps1` refuses to
start until this upgrade is done. **Nobody has run it on the application
databases; it needs the owner's decision.**

`scripts\migrate.ps1` always upgrades to the newest revision, so the steps
below now end at `0013`. Where this page says "revision 0011" or "revision
0012" in an expected output, read `0013`.

It was rehearsed on 2026-12-01 on disposable databases with representative
synthetic data, on both engines: backup, restore of that backup into a
separate database, `0008` to `0011`, then login, member permissions, password
change and budget reconciliation; every row that existed before was
unchanged (session `docs/sessions/2026-12-01-04.md`).

## What the upgrade changes

| Revision | Change | Existing rows |
| --- | --- | --- |
| `0009` | the application may read the schema revision | untouched |
| `0010` | membership status, invitations, password-change support | untouched; every existing membership is `active` |
| `0011` | sessions are issued by the database; invitation replacement rule | untouched; open sessions stay valid |
| `0012` | jobs can carry an input and a second (synthetic) kind; usage rows can record a requested model | untouched; existing jobs get an empty input, existing usage rows no requested model |
| `0013` | a third job kind is allowed (`evidence_brief`, the synthetic brief) | untouched; only the list of allowed kinds grows |

Review state: `0008` and the corrections in `0011` are accepted by Codex.
`0009` and `0010` were reviewed at commit `4717ef4`; that review asked for
two corrections (ACC-R1, ACC-R2), which are what `0011` contains. `0013`
(session 2026-12-02-03) is **awaiting review**: tested from `0012` with
existing rows and from an empty database, on disposable databases only. `0012`
(session 2026-12-02-01) is **awaiting review**: it was tested from `0011`
with existing rows and from an empty database, on disposable databases only,
and has not been rehearsed from a copy at `0008` the way `0011` was. Waiting
for its review before upgrading the application databases is reasonable. See
`BACKLOG.md` for the current acceptance status of each item.

## Before you start: the database port

Windows on this PC currently reserves TCP ports 55365-55464, which includes
the configured database port 55432. Check:

```powershell
scripts\doctor.ps1
```

If it reports `Database port 55432  FAIL  Windows has reserved ...`, use
another port. Either edit `GLOWLABS_DB_PORT` in `.env` once (permanent), or
set it for the current PowerShell window only, and then run **every** command
below in that same window:

```powershell
$env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_PORT=65432'
```

The data does not depend on the port. All scripts use the same effective
port; `scripts\db.ps1 status` tells you if a running server uses another one.

## Know what you are about to upgrade

Three things decide which database the commands touch: the engine, the
port, and the database name. Look at them before anything else:

```powershell
(Select-String -Path .env -Pattern '^GLOWLABS_DB_(ENGINE|PORT|NAME)=').Line
```

On 2026-12-01 this printed `GLOWLABS_DB_ENGINE=portable`,
`GLOWLABS_DB_PORT=55432`, `GLOWLABS_DB_NAME=glowlabs`. A value in
`$env:GLOWLABS_TEST_OVERRIDES` in the current window replaces the one in
`.env` for every script run from that window; `$env:GLOWLABS_TEST_OVERRIDES`
on a line by itself shows it (nothing printed means none).

The portable database and the Compose database hold **separate data**. Each
one you use has to be backed up and upgraded on its own; upgrading one does
nothing to the other. After starting the database, this confirms engine and
port in use:

```powershell
scripts\db.ps1 status
```

Expected for portable: `running (portable) on 127.0.0.1:<port>`. If it adds
"NOT the configured port", your window's settings and the running server
disagree: stop (`scripts\db.ps1 stop`) and start again from this window
before going on.

## Steps (portable PostgreSQL, the engine `.env` selects)

Run from the repository root, one line at a time, all in the same window.

```powershell
scripts\stop.ps1 -KeepDatabase
```
```powershell
scripts\db.ps1 start
```
```powershell
scripts\db.ps1 status
```
```powershell
scripts\backup.ps1
```

Note the file name it prints (`backups\glowlabs-<time>.dump`). Check that the
backup can be restored, into a new database that is thrown away afterwards
(use the name printed above):

```powershell
scripts\restore.ps1 -BackupFile backups\glowlabs-<time>.dump -TargetDatabase glowlabs_verify_before_0011
```

It must print `Checksum verified.`, row counts, and `schema revision: 0008`.
Compare the row counts with what you expect (on 2026-12-01 the portable
database had 4 users, 2 organizations, 3 brands, 42 jobs).

**Stop here and do not migrate** if the checksum is not verified, if the
restore fails, if the counts are not your data, or if the revision printed
is not `0008`: something is different from what this runbook assumes. Note
what you saw and ask before continuing.

Then upgrade:

```powershell
scripts\migrate.ps1
```

Expected last line: `Database 'glowlabs' is at revision head.`

## Verify

```powershell
scripts\doctor.ps1
```

Expected: `Database schema  OK  Database 'glowlabs': schema revision 0012, as
this code expects.`

```powershell
scripts\start.ps1
```

Expected: `Schema check: compatible ...` and then the three services start.
In the browser (`http://127.0.0.1:3100`):

1. Sign in with your usual account: it works, and your organization and
   brands are there.
2. Open **Members**: every existing member is listed as active.
3. Open **Budgets**: budgets and reservations are as before.
4. Open **Activity**: earlier jobs are listed.

People who were signed in before the upgrade stay signed in.

## The Docker Compose database

Only if you use that engine. Docker Desktop must be running. In a PowerShell
window, add the engine to the override (keep the port part if you needed it)
and repeat the same steps; back up into a separate folder:

```powershell
$env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_ENGINE=docker;GLOWLABS_DB_PORT=65432'
```
```powershell
scripts\db.ps1 start
```
```powershell
scripts\db.ps1 status
```

Expected: a line for the container `glowlabs-db-1` with `healthy` and
`127.0.0.1:<port>->5432`.

```powershell
scripts\backup.ps1 -OutputDirectory backups\compose
```
```powershell
scripts\restore.ps1 -BackupFile backups\compose\glowlabs-<time>.dump -TargetDatabase glowlabs_verify_before_0011
```

Same checks and the same stop rule as above (`Checksum verified.`,
`schema revision: 0008`, your row counts; on 2026-12-01: 4 users, 2
organizations, 3 brands, 12 jobs).

```powershell
scripts\migrate.ps1
```
```powershell
scripts\doctor.ps1
```

Expected: `Database schema  OK ... schema revision 0012`.

```powershell
scripts\db.ps1 stop
```

To look at it in the browser instead of stopping, run `scripts\start.ps1`
in this window and check the same four pages; stop afterwards with
`scripts\stop.ps1` from this window. Close the window when done: the engine
setting lives only in it, and `.env` still selects portable.

The two engines use the same port: stop one before starting the other. If
Docker Desktop shows an error dialog, do **not** choose "Reset to factory
defaults": that deletes the volume that holds this database.

## If something goes wrong

- **The upgrade stops with an error:** nothing was changed; the whole upgrade
  is one transaction. Keep the message and do not retry blindly.
- **You want the old state back after a successful upgrade:** there is no
  downgrade for a database in use (see `docs/accounts.md`, "Rolling back").
  The way back is the backup: restore it into a new database
  (`scripts\restore.ps1`), set `GLOWLABS_DB_NAME` to that database in `.env`,
  and run the code that matches `0008`. Everything written after the backup
  is not in the restored copy. This is a decision for the owner, never
  automatic.
- Keep the backup file and its `.manifest.json`; copy them to another disk.

## Afterwards

Remove the throwaway verification database when you no longer need it (it is
a full copy of your data):

```powershell
services\backend\.venv\Scripts\python.exe -m glowlabs.db.provision --database glowlabs_verify_before_0011 --drop
```

That command drops and recreates it empty; it only ever touches the database
named on the command line.
