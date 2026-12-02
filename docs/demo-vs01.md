# VS-01 demo runbook

A repeatable demonstration of the foundation slice on the Windows server,
with synthetic fixtures on an isolated stack. It does not touch the
application database, the application's files or `.env`, calls no external
service, and uses only `.test` accounts.

**What this is not:** acceptance of VS-01. VS-01 stays open until its
remaining gates are met: real Safari from a Mac, an installation on a clean
machine, a reboot test, and the owner's open decisions (ADR-010, -014, -015,
-023).

## Run it

The application must be stopped (the demo uses the same web and API ports).
If `scripts\doctor.ps1` reports that Windows has reserved the database port,
first set another one for this PowerShell window:

```powershell
$env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_PORT=65432'
```

Scripted walk-through, then everything is stopped again (about two minutes;
add `-NoBuild` to reuse the existing web build):

```powershell
scripts\demo.ps1
```

To click through it yourself afterwards, keep the stack running:

```powershell
scripts\demo.ps1 -KeepRunning
```

Then open <http://127.0.0.1:3100>. On the Docker Compose database:
`scripts\demo.ps1 -Engine docker` (with or without `-KeepRunning`).

### Stopping a demo left running

`demo.ps1` puts your PowerShell window's settings back when it returns, so a
bare `scripts\stop.ps1` uses the engine and port of `.env`. If the demo ran
on another engine or port, that would stop the web, API and worker but leave
the demo's database running. **Use the line the script prints**: it names
the engine and port the demo runs on and restores your own setting
afterwards. It works from any PowerShell window opened in the repository
root. It has this form (the script prints the real values):

Compose demo, database port 65432:

```powershell
$o = $env:GLOWLABS_TEST_OVERRIDES; $env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_ENGINE=docker;GLOWLABS_DB_PORT=65432'; scripts\stop.ps1; $env:GLOWLABS_TEST_OVERRIDES = $o
```

Portable demo, database port 65432:

```powershell
$o = $env:GLOWLABS_TEST_OVERRIDES; $env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_ENGINE=portable;GLOWLABS_DB_PORT=65432'; scripts\stop.ps1; $env:GLOWLABS_TEST_OVERRIDES = $o
```

With the configured port the last part reads `GLOWLABS_DB_PORT=55432`. If a
database server was already running before the demo started, the printed
line ends in `scripts\stop.ps1 -KeepDatabase` and leaves that server running.

Check that everything stopped:

```powershell
scripts\doctor.ps1
```

The three port lines must say `free (service not running)` (or, while
Windows reserves the configured database port, the reserved-port message for
it). For Compose, `docker ps -a` shows `glowlabs-db-1` as `Exited` and
`docker volume ls` still lists `glowlabs_glowlabs-pgdata`: stopping never
removes data.

Without `-KeepRunning` nothing of this is needed: the script stops what it
started itself, and leaves a database server alone if it was already running.

The demo database is `glowlabs_demo` (dropped and rebuilt on every run), its
files are in `.run\demo-storage`.

## Expected output

Thirteen `PASS` lines and `DEMO PASSED: 13 steps.` A `FAIL` line stops the
run with exit code 1.

| Step | What it shows |
| --- | --- |
| 01 | The web is up; a visitor without a session is not let in |
| 02 | `owner@aurora.test` signs in; one organization, Aurora Studio, role owner |
| 03 | The organization's two brands; nothing of the other tenant |
| 04 | A measurable goal is created for a brand; a sales goal measured with engagement data is refused (likes are not sales) |
| 05 | Two snapshot jobs for the same brand succeed and produce the same profile hash: the job is deterministic |
| 06 | The job's result, its audit trail, and one usage record: duration measured; tokens and cost `null` with a reason, not zero |
| 07 | A file is uploaded and downloaded with the same SHA-256; an executable renamed to `.png` is refused |
| 08 | `owner@boreal.test`, the second tenant, gets 404 for the first tenant's brands, job, result, file, goals and members, through either organization's address |
| 09 | A viewer can read but not change, and cannot see members |
| 10 | A person invited by the owner creates an account with their own password; the invitation link works once |
| 11 | Changing the password ends every session of that user; only the new password signs in |
| 12 | Revoking a membership closes the organization for the member's open session at once |
| 13 | An administrator cannot replace an invitation for an owner; the original link still works |

Steps 10 to 13 are the account journeys of the latest review corrections
(ACC-R1, ACC-R2). They use accounts created during the run.

### Second part: the offline provider slice (F2-01)

After the thirteen steps the script runs `scripts\demo_f201.py`. The demo
stack switches on the built-in **fake** provider (and only the demo and test
stacks do). Five more `PASS` lines follow, each with the address of a job
page and what to look at there:

| Job | Ends | What it shows |
| --- | --- | --- |
| success, a model was requested | Succeeded | a synthetic result with a notice; requested model `anything-1` and reported model `fake-deterministic-1`, shown separately |
| success, no usage and no model reported | Succeeded | tokens and cost "Unknown: the provider did not report it", never zero |
| rate limited twice, then success | Succeeded, attempt 3 | two scheduled retries that wait at least the 2 s the provider asked for; three usage rows |
| output that is not valid | Failed | marked as a simulated failure; the output is discarded; no result is stored |
| the provider needs a new sign-in | Failed, attempt 1 | not retried; the page says the failure is simulated and that nobody has to sign in |
| synthetic brief for the goal "Saturday tasting bookings" | Succeeded | the goal, six invented observations, two hypotheses, then hook, beats, shots, call to action and how to measure; see [briefs.md](briefs.md) |

**All of it is synthetic.** No AI is called, no credential is read, nothing
is paid. It shows how GlowLabs records each outcome, not what a real
provider does. Details: [providers.md](providers.md).

With `-KeepRunning`, sign in as `owner@aurora.test` and open the printed
addresses. Things worth checking by hand: the goal form on a brand page
(Reach offers Number only; Engagement rate offers Percent and Ratio; going
from Revenue to Reach removes Money and the currency; see
[goals.md](goals.md)), and a brief of your own: on the brand page, **Briefs
(synthetic preview)** → choose a goal → **Generate synthetic brief**. The
demo path and the feedback to collect are in [briefs.md](briefs.md).

## Clicking through it (with `-KeepRunning`)

Fixture users; all share the generated password in your local `.env`
(`(Select-String GLOWLABS_SEED_PASSWORD .env).Line`):

| Organization | User | Role |
| --- | --- | --- |
| Aurora Studio | `owner@aurora.test` | owner |
| Aurora Studio | `editor@aurora.test` | editor |
| Aurora Studio | `viewer@aurora.test` | viewer |
| Boreal Media | `owner@boreal.test` | owner |

1. Sign in as `owner@aurora.test`. The organization selector shows Aurora
   Studio; the language selector switches between English and Spanish.
2. **Brands** → Café Lumen: the goal created by the script is listed; create
   another one.
3. **Briefs (synthetic preview)**: choose "Saturday tasting bookings",
   press **Generate synthetic brief**, read the result; back on the brand
   page, **Open brief** reopens it.
4. **Create snapshot**: the job page shows progress, then the result, the
   audit trail, and "Usage and cost" with unknown values labelled as unknown.
5. **Files**: upload an image, download it again.
6. **Budgets**, **Members**, **Account**: owner pages.
7. Sign out, sign in as `owner@boreal.test`: only Fjord Outdoor is visible.
   Pasting an address of the first tenant (a brand or a job) shows "not
   found".
8. Sign in as `viewer@aurora.test`: no create buttons, no Budgets or Members.

## Automated evidence behind the demo

| Command | What it covers |
| --- | --- |
| `scripts\test.ps1` | backend suite (368 tests on 2026-12-01), web typecheck, 14 web unit tests |
| `scripts\e2e.ps1` | 28 browser journeys in Edge and 28 in Chrome on an isolated stack |
| `pytest docs/reviews/<file>.py` | the reviewer's probes, each file alone |

Not run, and not claimed: real Safari, a clean Windows machine, a second
machine, a reboot.
