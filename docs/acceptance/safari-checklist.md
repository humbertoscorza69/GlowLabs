# Safari acceptance checklist (VS-01)

Status: **NOT RUN.** No Mac and no authorized connection to the Windows
server were available to any development session. This checklist is ready
for the day they are.

Who: the partner, in **Safari on her Mac**. GlowLabs runs on the owner's
Windows PC; nothing is installed on the Mac. Time: about 20 minutes.

Everything below uses the **demo stack**: synthetic fixtures in a throwaway
database (`glowlabs_demo`). No real client data, no real account, nothing is
published or sent anywhere.

## Before the session (owner)

1. An **authorized way for the Mac to reach the web address** must exist.
   Today there is none: the web, the API and the database listen on loopback
   (`127.0.0.1`) only, and remote access has not been authorized (see
   [vs01-remaining.md](vs01-remaining.md), "Access prerequisites"). Do not
   improvise one for this test. If there is no approved path, this checklist
   stays NOT RUN.
2. On the Windows PC, from the repository root, start the demo and leave it
   running (if `scripts\doctor.ps1` reports that Windows reserved the
   database port, first set
   `$env:GLOWLABS_TEST_OVERRIDES = 'GLOWLABS_DB_PORT=65432'` in that window):

   ```powershell
   scripts\demo.ps1 -KeepRunning
   ```

   Expected: `DEMO PASSED: 13 steps.` and a line that stops the demo later.
3. Give the partner, by a channel you trust: the address to open, the user
   `owner@aurora.test`, the user `owner@boreal.test`, and the fixture
   password (`(Select-String GLOWLABS_SEED_PASSWORD .env).Line`). It is a
   generated password for invented users, not a real credential, but treat
   the address as private.
4. Keep a small image (PNG or JPEG, under 1 MB) ready on the Mac, or let her
   use any screenshot.

## Evidence to collect (partner)

- Safari version (**Safari → About Safari**) and macOS version
  (** → About This Mac**), written down once.
- One screenshot per step marked 📷, full window, with the address bar
  visible.
- For every step: **OK**, or what happened instead (a sentence and a
  screenshot).
- For the download step: the size of the downloaded file as Finder shows it.

Send the notes and screenshots to the owner. They contain only invented
data.

## Steps

| # | Do | Expect |
| --- | --- | --- |
| 1 | Open the address in Safari | The **Sign in** page, in English. No certificate warning that you have to bypass (if there is one, stop and tell the owner) |
| 2 📷 | Sign in as `owner@aurora.test` | The **Brands** page. Top bar: organization **Aurora Studio**, a language selector, **Sign out**. Brands **Café Lumen** and **Nido Yoga**; no **Fjord Outdoor** |
| 3 | Reload the page (⌘R) | Still signed in, same page |
| 4 📷 | Open **Café Lumen** | Heading "Café Lumen" with the accent shown correctly; sections **Goals** and **Files**; a goal "Newsletter sign-ups (demo)" is listed |
| 5 📷 | In **Goals**, create a goal: name "Safari test", type Leads, metric Leads, source Web analytics, unit Count, baseline 10, target 20, start and deadline two dates in the future (use Safari's date picker) | The goal appears in the list with your dates shown in a readable format |
| 6 | Create another with the deadline **before** the start | A clear message that the deadline must be after the start; nothing is added |
| 7 📷 | Press **Create snapshot** | A job page; the status moves to **Succeeded** by itself within a few seconds, without reloading |
| 8 📷 | On that page, read **Usage and cost** | A duration is shown; tokens and cost say **Unknown** with a reason ("no AI was used"), **not 0** |
| 9 | Open **Full result (JSON)** | A block of text that includes `"profile_hash"` |
| 10 📷 | Back on the brand page, **Files**: choose your image and press **Upload file** | The file is listed with its name, type (PNG or JPEG image) and size |
| 11 | Press **Download** for that file | Safari downloads a file with the same name; it opens as the same image; note its size |
| 12 📷 | Change the language selector to **ES · Español** | Menus and headings switch to Spanish ("Marcas", "Objetivos", "Archivos"); the brand's own text stays as it was |
| 13 | Reload (⌘R), then quit Safari completely (⌘Q), open it again and return to the address | Still Spanish. (You may have to sign in again after quitting; that is fine. The language must be remembered.) |
| 14 | Switch back to **EN · English** | English again |
| 15 📷 | **Sign out**, then sign in as `owner@boreal.test` | Organization **Boreal Media**; only the brand **Fjord Outdoor**; nothing of Aurora Studio |
| 16 📷 | While signed in as `owner@boreal.test`, paste the address of the Café Lumen page you screenshotted in step 4 | "Not found" (or you are shown nothing of that brand). You must **not** see Café Lumen |
| 17 | **Sign out**. Press Safari's **Back** button | You are not shown private pages again; you land on **Sign in** |

Also note anything that looks wrong even if it "works": text cut off,
buttons out of place, a date in a strange format, a page that needs a reload
to update.

## After the session (owner)

Stop the demo with the line `demo.ps1` printed. Add the result to the
backlog (F1-07): Safari and macOS versions, date, which steps passed, the
screenshots' location. Only then may "real Safari" stop being NOT RUN.

## What this does not cover

Automated Edge and Chrome tests already cover these journeys on Windows (56
tests). This checklist only answers "does the same work in real Safari on a
Mac". It is not a security review of remote access.
