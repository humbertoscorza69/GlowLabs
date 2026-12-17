# Live pilot runbook: Instagram connection (read-only)

Status on 2026-12-15: **prepared, rehearsed against the stand-in for Meta
only. Nothing here has run against Meta.** Public exposure and the upgrade of
the application databases are pending decisions of the owner and are not part
of this runbook's first two phases.

Background and the sources of every Meta fact: [instagram.md](instagram.md).

## Phases

| Phase | What | Needs | State |
| --- | --- | --- | --- |
| 0 | Rehearsal on the stand-in | Nothing outside this PC | Done, see "Rehearsal" |
| 1 | First smoke test: the owner authorizes one professional test account from the server's own browser | Meta configuration (B); an HTTPS origin that resolves on the server (A); live settings (C) | Not run |
| 2 | A real client opens a connection link from their own network | Phase 1 green; the HTTPS origin reachable from the internet; items in "Before a real client link" | Pending the owner's decision |

Phase 1 does not need public exposure: Meta redirects the *browser*, so the
callback only has to resolve in the browser that authorizes. Phase 2 does.

## A. The HTTPS callback

One address, for members and for client links:

```
https://<host>/api/v1/meta/oauth/callback
```

With the proposed host: `https://app.glowlabsia.es/api/v1/meta/oauth/callback`.

- It must be saved in the Unified Login configuration's redirect list and be
  equal, character for character, to `GLOWLABS_META_REDIRECT_URI`. Meta
  matches strictly; only `state` may differ. No trailing slash, no port unless
  the browser really uses one, no query.
- `<host>` must be the origin passed to `scripts\pilot.ps1 -PublicOrigin`.
- Something on the server must terminate TLS for `<host>` with a certificate
  the browser accepts and forward every path to `http://127.0.0.1:3300` (the
  pilot web port), keeping the `Host` header. **This is not set up and no
  script here does it.** For phase 1 the name can resolve to the server
  itself only. Choosing the tool, the certificate and any hosts or DNS entry
  is the owner's authorization.
- Paths a client's browser uses in phase 2: `/connect`, `/connect/result`,
  `/api/v1/meta/client-link/*`, `/api/v1/meta/oauth/callback`, and the
  static files of the web app. A member's browser uses the whole app.

### State of `app.glowlabsia.es` on 2026-12-15

Inspected, nothing changed:

- `app.glowlabsia.es` has no DNS record.
- `glowlabsia.es` is served by the registrar's nameservers
  (`*.dns-parking.com`), not by Cloudflare. The apex and `www` point to the
  existing website. A Cloudflare Tunnel hostname needs the zone on
  Cloudflare: a CNAME at another DNS provider to a tunnel does not work.
- The `Cloudflared` Windows service on this PC runs a tunnel of another
  project (one hostname, not GlowLabs). It is left as it is. The pilot gets
  its own tunnel and its own process, started and stopped with the pilot.

Done on 2026-12-16, with the owner's approval and in the owner's signed-in
dashboards:

- `glowlabsia.es` added to the owner's Cloudflare account, free plan. The
  registrar's list had exactly three records (apex A, `www` CNAME, the Meta
  verification TXT); all three are in Cloudflare with the same values, **DNS
  only** (the website sits behind its own Cloudflare; proxying it twice
  breaks it). No DNSSEC delegation existed.
- Nameservers at Hostinger changed from `byte`/`pixel.dns-parking.com` to
  `pola.ns.cloudflare.com` and `venkat.ns.cloudflare.com`. To revert: at
  Hostinger, DNS / Nameservers → "Utilice los servidores de nombres
  Hostinger".
- The other project's tunnel (`SkyNet`) was not touched.

- Zone active on Cloudflare (registry delegation seen 2026-12-16).
- Tunnel **`glowlabs-pilot`** created from the command line after
  `cloudflared tunnel login` (authorized for `glowlabsia.es` only). Its
  certificate and credentials are in `%USERPROFILE%\.cloudflared\`; never
  in git or chat. Config: `.local\pilot	unnel.yml` (git-ignored). One
  ingress rule: `app.glowlabsia.es` → `http://127.0.0.1:3300`, then 404.
  PostgreSQL, the API port, the worker and storage are not routed.
- DNS: proxied CNAME `app.glowlabsia.es` → the tunnel.
- Zone firewall rule "GlowLabs pilot: client paths public, rest owner only"
  (Security rules → Custom rules, action Block): on `app.glowlabsia.es`,
  every path except `/connect*`, `/api/v1/meta/client-link/*`,
  `/api/v1/meta/oauth/callback`, `/_next/static/*` and `/favicon.ico` is
  blocked unless the request comes from the server's own public IPv4
  address. **If that address changes, the owner is locked out of
  `/login` until the rule is edited.** Cloudflare Access (e-mail login)
  would be better; it needs the Zero Trust sign-up, which only the owner
  can do.

Run and stop the tunnel (a separate process; the `Cloudflared` service of
the other project is not involved):

```powershell
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --config .local\pilot	unnel.yml --no-autoupdate run
```

Stop it with Ctrl+C. With the tunnel or the stack down the public name
answers with a Cloudflare error page.

Checked on 2026-12-16, mock mode, stack started with
`-PublicOrigin https://app.glowlabsia.es -TrustedProxyHops 1`:

- `https://app.glowlabsia.es/connect` 200 with a certificate the client
  accepts; callback 303; from the server's address also `/login` 200.
- Through Cloudflare, 64 requests to `client-link/inspect` with a forged
  `X-Forwarded-For` each time: 60 pass, 4 get 429 with `Retry-After`. So
  the address Cloudflare appends is the one counted: `-TrustedProxyHops 1`
  is right for this chain.
- Ports 8300, 3300 and 65432 on the public name: no connection.
- Cloudflare's rule simulator (a request not from the server's address):
  `/login` 403 by the custom rule; `/connect` 200; callback 303.
- **Not done: a request from a real device on another network.** The
  fetch tools of this session run on the server itself.
- Stack, tunnel and database stopped afterwards.

Checked on loopback on 2026-12-15, mock mode, headers written as the edge
would write them: 60 requests per address and minute, then 429 with
`Retry-After`; a different left-hand (client-written) entry does not escape
the limit; another address is not affected; two hosts of one IPv6 /64 share
a bucket; a foreign `Origin` gets 403.

## B. Meta app: Unified Login configuration

Done by the owner in the Meta app dashboard. GlowLabs never sees the
dashboard. Unified Login only; not the older Instagram Login or Facebook
Login flows.

### State of the Meta app on 2026-12-16

Seen and changed in the owner's signed-in dashboard, with the owner's
instruction. No secret was opened or read.

- App `GlowLabs`, ID `1166756809170457`, business portfolio GlowLabs, mode
  **In development / Unpublished**. One administrator. No testers and **no
  Instagram Testers**.
- Use cases present: Marketing API and Instagram API. Nothing was changed in
  the Marketing API use case.
- The dashboard's "Create new configuration" button only offers a fixed
  template (`ads_management`, `ads_read`, `instagram_basic`,
  `instagram_manage_messages`, `instagram_manage_comments`,
  `instagram_content_publish`; no insights; not editable). **Not used.**
  Answer to record question 1: with a custom configuration, messaging is
  simply never selected.
- Added to the app (Instagram API → Permissions and features):
  `instagram_basic` and `instagram_manage_insights`, both "Ready for
  testing" (standard access).
- Created by hand (Facebook Login for Business → Configurations → Create
  configuration): **"GlowLabs IG read-only pilot", Configuration ID
  `4505712913091737`**. General; system-user access token; expiry **60
  days**; asset Instagram accounts (required), nothing else; permissions
  exactly `instagram_basic` and `instagram_manage_insights`. The dashboard
  added no Page permission as a dependency. It shows the configuration as
  "Instagram Login Compatible".
- Redirect URL saved for it:
  `https://app.glowlabsia.es/api/v1/meta/oauth/callback`.
- The login address the dashboard generates carries `display=popup` and
  `override_default_response_type=true`, which GlowLabs does not send
  (it sends `response_type=code`). Unverified until the first real
  authorization.
- Empty in the app: deauthorize callback, data-deletion URL.

The steps below are how it was done; kept for a rebuild.

1. Use cases → "Manage messaging & content on Instagram" → Customize → **API
   setup with Unified login** → **Create new configuration**.
2. Assets: the Instagram account. No ad account.
3. Permissions: `instagram_basic` and `instagram_manage_insights`. Meta lists
   `pages_show_list`, `pages_read_user_content` and `pages_read_engagement`
   as their dependencies; keep them if the dashboard adds them. Remove every
   publishing, comment, messaging and ads permission the dashboard allows
   removing. **Write down whether `instagram_manage_messages` could be
   removed** (unverified; GlowLabs calls no messaging endpoint either way).
4. Write down the token expiry the preview shows (never, or 60 days).
5. **Use this configuration**. Save the redirect address of A exactly. Copy
   the Configuration ID.
6. App in development mode: Roles → add the professional test account as
   **Instagram Tester**; accept the invitation from that account. Meta's
   test users are not supported; it must be a real professional account.
   With standard access only accounts with a role on the app can authorize.

### First live attempt, 2026-12-17

Live stack on `https://app.glowlabsia.es`, a 2-hour link for "Pilot Brand"
opened in the owner's Chrome (signed in to Facebook as the app administrator):

- `/connect` showed the brand, the two permissions and the expiry;
  "Continue to Instagram" opened Meta's "Facebook Login for Business" dialog
  for the app `GlowLabs`. So Meta accepts the app ID, the configuration ID
  and the redirect URI as sent.
- The dialog offers the business portfolio `GlowLabs` and **no Instagram
  account**: "Instagram Pro account required". Business settings →
  Accounts → Instagram accounts of that portfolio: "No Instagram accounts
  added". **Blocker**: nothing can be authorized until a professional
  Instagram account is added there (it asks for that account's Instagram
  sign-in; owner only).
- Cancel on Meta's dialog came back to `/connect/result?outcome=denied`
  with "The authorization was not given, so nothing was connected".
- No token, profile, media or insight has been read from Meta yet.

## C. Live settings

Typed by the operator into the PowerShell window that will start the pilot
stack. Never in chat, never in git, and not written to `.env` by any script.

| Setting | Value |
| --- | --- |
| `GLOWLABS_META_APP_ID` | From the Meta app |
| `GLOWLABS_META_APP_SECRET` | From the Meta app |
| `GLOWLABS_META_CONFIG_ID` | The Configuration ID of B.5 |
| `GLOWLABS_META_REDIRECT_URI` | The address of A |
| `GLOWLABS_META_TOKEN_KEY` | 32 random bytes, base64. Keep it for the life of the pilot database: without it every stored authorization is unreadable |
| `GLOWLABS_META_GRAPH_VERSION` | Optional; default `v27.0` |

A key (printed once; store it where the other secrets are kept):

```powershell
services\backend\.venv\Scripts\python.exe -c "from glowlabs.integrations.meta.crypto import new_key; print(new_key())"
```

`scripts\pilot.ps1` sets the rest for its own processes only: live mode, the
pilot database, ports, public base address, allowed origins, Secure cookies.

## D. The pilot database

Disposable, on the portable PostgreSQL (port 65432), named `glowlabs_pilot`,
at the schema head of this code (**`0017`**: `0016` plus the pending
replacement and the import checkpoint columns). The application databases stay at
`0008` and are not touched; the script refuses any name that does not start
with `glowlabs_pilot` and never uses the Docker engine.

```powershell
scripts\pilot_db.ps1 -Recreate
```

It prints the revision, seeds one organization, one owner
(`pilot-owner@glowlabs.test`) and one brand ("Pilot Brand"), and writes the
generated password to `.local\pilot\credentials.json` (git-ignored). Without
`-Recreate` an existing pilot database is migrated and kept.

## E. Start and stop

```powershell
scripts\pilot.ps1 start -Mode live -PublicOrigin https://<host> -TrustedProxyHops 1
```

```powershell
scripts\pilot.ps1 status
```

```powershell
scripts\pilot.ps1 stop
```

- Loopback only: API `127.0.0.1:8300`, web `127.0.0.1:3300`. The script opens
  no public port and no tunnel.
- `-TrustedProxyHops 1` only when the TLS terminator of A sets or appends
  `X-Forwarded-For` itself. Otherwise leave it out (0): all requests then
  share one rate-limit bucket, which is safe but coarse.
- Cookies are Secure with `-PublicOrigin`: sign in at `https://<host>/login`,
  not at the loopback address.
- `stop` leaves the database server running and the data in place.

## F. First smoke test (phase 1)

Small first: one run of at most 50 media.

1. Sign in at `https://<host>/login` as the pilot owner. Open **Pilot Brand**
   → Instagram → **Connect**.
2. On Meta's screen: **record the permissions listed** (expected: read-only
   ones). Authorize the professional test account.
3. Back in GlowLabs: the brand shows the account and "connected". If several
   accounts come back, choose one.
4. Run:

```powershell
services\backend\.venv\Scripts\python.exe scripts\pilot_smoke.py --base-url https://<host> --max-items 50
```

   It signs in as the pilot owner through the API and never handles a Meta
   credential or token. Steps, each PASS or FAIL: sign in; connection
   (status, profile, granted permissions); quick sync (latest 25); recent
   Reels with the metrics that came back and, for each missing one, the
   stored reason; history import until it completes, pauses or fails;
   report. Exit code 0: all passed; 1: a step failed; 2: could not start.
5. Read `.local\pilot\smoke-<UTC>.md` (and `.json`). It records what the
   provider returned: field presence per media type, the metric availability
   table, counts against the provider's own media count, oldest date
   reached, rate-limit hits, coverage gaps with their codes. Add `--redact`
   to replace usernames, media ids and the brand before sharing a report.
6. Compare five posts' numbers with the Instagram app by hand.
7. If all is right, run the import to the end (**Resume** on the brand page,
   or the smoke test again with `--max-items 0`), and read the new report.
8. Client-link variant, still on the server: **Generate client connection
   link**, open it in a private window, authorize the *same* account
   (renewal, immediate), then with a second tester account (must show
   "waiting for the agency", then approve or reject on the brand page).
9. Disconnect in GlowLabs. In the test account's business portfolio, remove
   GlowLabs from connected apps. `scripts\pilot.ps1 stop`.

### What to record

The points Meta's pages did not settle. One line each in the session
handoff, with the report file name.

| # | Question | Where it shows |
| --- | --- | --- |
| 1 | Could `instagram_manage_messages` be removed from the configuration? | Dashboard, B.3 |
| 2 | Does the callback carry `state`, and which parameters on denial? | Deny once on purpose; brand page shows "denied" |
| 3 | Does the code exchange accept `redirect_uri`? | Connection succeeds or fails with a provider code |
| 4 | Permissions and expiry `debug_token` reports | Report: connection step |
| 5 | Do `/media`, `caption`, `media_product_type` behave as documented? | Report: field presence |
| 6 | Token expiry: never or 60 days | Brand page; report |
| 7 | Default and maximum page size; are cursors returned? | Report: pages and counts; API log |
| 8 | Does `until` include its own second? | Report: seen against new after a resume (either way nothing is lost) |
| 9 | Archived media, media from before the account became professional | Report: `provider_count_mismatch`, skipped |
| 10 | Insights of old or ineligible media: which error | Report: unavailable metrics by reason |
| 11 | Rate limit met? After how many calls? | Report: rate-limit hits; import "waiting" |
| 12 | What removing the app from the portfolio does to the next read | Brand asks to authorize again |

A smoke test passes when every step is PASS, the five compared posts match,
and every gap in the report has an explanation from the list above.

## Rehearsal (phase 0)

Run on 2026-12-15 against the stand-in, database `glowlabs_pilot`:

```powershell
scripts\pilot_db.ps1 -Recreate
```

```powershell
scripts\pilot.ps1 start -Mode mock
```

```powershell
services\backend\.venv\Scripts\python.exe scripts\pilot_mock_authorize.py
```

```powershell
services\backend\.venv\Scripts\python.exe scripts\pilot_smoke.py --max-items 50
```

Result: revision `0017`; six steps PASS; with a limit of 50 the import
paused at the limit; run to the end it stored 137 media against the
stand-in's own count of 140, with gaps `provider_count_mismatch` and
`insights_older_than_retention`. The stand-in's numbers are invented; this
proves the tooling, not Meta.

## Before a real client link (phase 2)

Not done; each needs the owner.

1. Phase 1 green, with the table above filled in.
2. Decision and authorization for public exposure of `https://<host>`: how
   TLS is terminated, what is reachable (at least the paths in A), who
   operates it. `GLOWLABS_TRUSTED_PROXY_HOPS` set for the real chain and the
   rate limits checked from outside.
3. Who the client is to Meta: an Instagram Tester on the app (development
   mode), or the app in live mode with advanced access to
   `instagram_basic` and `instagram_manage_insights` (app review and
   business verification).
4. Data-deletion and deauthorization callbacks and the privacy policy text
   (Meta platform terms). Not built.
5. Where the pilot's data lives: the disposable pilot database, or the
   application database upgraded `0008` → `0017` (separate authorization,
   [upgrade-0011.md](upgrade-0011.md)).
6. Independent review of the 2026-12-15 changes (rate limits, approval,
   import fixes).
7. Safari and a second machine: not tested.

## G. After the pilot: App Review and advanced access

Read from Meta's documentation and from the app dashboard on 2026-12-17.
Nothing here has been submitted.

**Today.** The app is Unpublished with standard access. Meta: apps in
development mode "can only request permissions from role users". A client
must be a **Tester** on the app (her Facebook user; invited from the app's
roles, which for this app are edited in Meta Business Suite; she accepts the
request). Roles page on 2026-12-17: one administrator, 0 testers, no pending
invitation. The page also has "Instagram Testers"; Meta's pages for Facebook
Login do not mention that role, so whether it matters here is unverified.

Her Instagram account must be professional, connected to a Facebook Page on
which she can do admin-level tasks, and in a business portfolio she can pick
in Meta's dialog. If the dialog says "Instagram Pro account required", the
portfolio she picked has no Instagram account (seen with the owner's own
portfolio).

**For customers without a role** the app needs advanced access to
`instagram_basic` and `instagram_manage_insights`, then Live mode:

| # | What | State on 2026-12-17 |
| --- | --- | --- |
| 1 | Business verification of the portfolio that owns the app ("required to get Advanced Access"); only a portfolio admin can do it | Not checked |
| 2 | App settings → Basic: privacy policy URL, app icon 1024x1024, category, contact e-mail, data deletion instructions URL or callback | Privacy policy, terms, data deletion and category empty |
| 3 | Privacy policy that says how a user requests deletion; a public page on `glowlabsia.es` | Missing (the site answers 404) |
| 4 | App purpose set to clients, not "yourself or your own business" | Not checked |
| 5 | One successful API call with each permission within 30 days before submitting (logged up to 2 days later) | None yet: no account has authorized |
| 6 | Per permission: own usage description and a screencast of the whole login, including choosing the Instagram account | Not written |
| 7 | Dependent permissions go in the same submission. Meta's permission list: `instagram_basic` depends on `pages_show_list` and `pages_read_user_content`; `instagram_manage_insights` on `instagram_basic`, `pages_read_engagement`, `pages_show_list` (second line read from a summary, verify in the dashboard) | The login configuration holds only the two Instagram permissions; check what the dashboard adds when requesting |
| 8 | Reviewer access: a stable HTTPS address, step-by-step instructions, a test login for GlowLabs that is not a personal Meta account | The pilot address is limited to the connection pages and runs on the owner's PC only while started |
| 9 | Data handling questions (asked once business verification is approved) | Not done |
| 10 | After approval: switch to Live mode ("only ... after you have completed App Review") | Unpublished |
| 11 | Every year: Data Use Checkup | Later |

Meta's stated decision time: "within a week". Access Verification for tech
providers was retired on 2026-10-09; business verification, App Review and
the data handling duties remain. Limits: 3 submissions in progress.

Open points for GlowLabs before submitting: a deauthorize callback and a
data deletion path in the product (the app's fields are empty and the
backend has no such endpoint checked against Meta); where reviewers sign in
if the server is the owner's PC; whether Meta's own Instagram Login
(`instagram_business_basic`) would need less. None is decided.
