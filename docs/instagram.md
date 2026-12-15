# Instagram connection (read-only)

Status: **implemented against a stand-in for Meta, awaiting independent
review. Never run against Meta.** The live path is written from Meta's
documentation and has not been exercised: the Meta app has no compatible
login configuration yet and GlowLabs has no HTTPS address.

What it does: a brand's owner or administrator authorizes GlowLabs to read
one Instagram professional account; GlowLabs stores that authorization
encrypted, reads the profile and the 25 most recent posts on request, shows
which numbers the account and the API expose and which they do not, and can
be disconnected. It publishes nothing, replies to nothing, sends no message
and touches no ads. No code for any of those exists in this slice.

Added on 2026-12-15, same status (stand-in only, awaiting review): the
**client connection link** and the **history import**. They are described in
their own sections below, with the requirements for a live pilot.

## Which Meta login

The owner checked the live Meta app on 2026-12-14: the Instagram API setup in
use is **Unified Login**; the older Instagram Login setup is not available
for the app; the dashboard shows "No compatible configurations found".

Unified Login is Facebook Login for Business with a configuration that has
Instagram assets. It is neither the older "Instagram Login" (permissions
named `instagram_business_*`, host `graph.instagram.com`) nor the older
"Instagram API with Facebook Login" (Facebook Page required, `/me/accounts`).
GlowLabs implements Unified Login only.

## What Meta's documentation says

Read on 2026-12-14 through a fetching tool that returns pages summarized, so
wording is paraphrase. `D` = `https://developers.facebook.com`.

| Topic | What the page says | Page |
| --- | --- | --- |
| What it is | The client logs in with Instagram or Facebook; no Facebook Page needed | `D/documentation/instagram-platform/instagram-api-with-unified-login` |
| Token | A business-integration system-user token owned by the client's business portfolio; calls go to `graph.facebook.com`; Instagram user tokens do not work | same; `.../authentication` |
| Prerequisites | App with the use case "Manage messaging & content on Instagram", owned by a business portfolio, using Facebook Login for Business; app admin role; an HTTPS redirect URL; a real professional account (test users are not supported) | `.../instagram-api-with-unified-login/get-started` |
| Authorize | `https://www.facebook.com/dialog/oauth` with `client_id`, `config_id`, `redirect_uri` (must equal the one saved in the configuration), `response_type=code` | get-started |
| No `scope` | With a configuration, `config_id` replaces `scope` | `D/docs/facebook-login/facebook-login-for-business` |
| Code exchange | `GET graph.facebook.com/v27.0/oauth/access_token` with app id, app secret and code, server side | get-started |
| Accounts | `GET /me/assigned_instagram_accounts?fields=id,username` (needs `instagram_basic`); `GET /me?fields=client_business_id` | get-started |
| Inspect a token | `GET /debug_token`: `is_valid`, `scopes`, `expires_at`, `app_id` | `D/docs/graph-api/reference/debug_token` |
| Token lifetime | Set by the configuration: never expires by default, or 60 days | authentication; facebook-login-for-business |
| Permissions | Profile, account discovery, media: `instagram_basic`. Insights: plus `instagram_manage_insights` | get-started; `D/docs/instagram-platform/reference/instagram-media/insights` |
| Access levels | Standard access is automatic and covers only people with a role on the app. Other accounts need advanced access per permission (app review), live mode, and business verification | get-started; `.../permissions`; `D/docs/instagram-platform/overview` |
| Testing in development | Add the account as an Instagram Tester and accept the invitation | get-started |
| Redirect address | HTTPS; strict matching against the saved list, exact except `state` | `D/docs/facebook-login/security` |
| Denied consent (generic flow) | `error=access_denied`, `error_reason=user_denied` | `D/docs/facebook-login/guides/advanced/manual-flow` |
| Token no longer valid | Error code 190 (subcodes 458 app removed, 460 password changed, 463 expired, 467 invalid) | `D/docs/graph-api/guides/error-handling` |
| Ending access | The client removes the app from its business portfolio's connected apps; the app should stop retrying and ask to reconnect | authentication |
| Media insight metrics | Feed: `reach`, `views`, `saved`, `shares`, `total_interactions`, and others. Reels add watch-time metrics. `impressions` and `plays` were removed in 2025 | instagram-media/insights |
| Graph API version | v27.0, introduced 2026-11-04; a version lives at least two years | `D/docs/graph-api/changelog`; `.../guides/versioning` |
| Platform terms | Delete data on request and when no longer needed; do not share tokens or the app secret; a public privacy policy explaining deletion | `D/terms/dfc_platform_terms/` |

**Could not be confirmed from a fetched official page** (each is handled
conservatively in the code and must be observed in the first live test):

1. Whether `instagram_manage_messages` can be removed from a Unified Login
   configuration. Meta lists it as required in the default one. GlowLabs
   calls no messaging endpoint either way.
2. Whether Unified Login returns `state` and the denial parameters exactly as
   the generic flow does. GlowLabs treats a callback without a valid state as
   invalid and any callback without a code as denied.
3. Whether the code exchange needs `redirect_uri`. GlowLabs sends it, as the
   generic flow requires.
4. The exact body of the code-exchange answer. GlowLabs reads only
   `access_token` and takes expiry and permissions from `debug_token`.
5. Whether `/{ig-user-id}/media`, `caption` and `media_product_type` behave
   the same under Unified Login. A field that does not come back is shown as
   unavailable.
6. Whether `http://localhost` is accepted as a redirect in development mode.
   Assume it is not.
7. Whether any call revokes a business-integration token. None is
   documented, so disconnecting is local (below).
8. The meaning of "No compatible configurations found". The nearest
   documented cause: only a configuration created through "Create new
   configuration" in the Unified Login setup (or one labelled "Instagram
   Login Compatible") can be used.

## Setup that remains (owner, in the Meta app and on the server)

Nothing below was done in this session.

**A. An HTTPS address for GlowLabs.** Meta sends the browser back to
`https://<host>/api/v1/meta/oauth/callback`. Proposed host:
`app.glowlabsia.es`. GlowLabs serves plain HTTP on loopback today. This needs
a decision on how the dashboard is reached over HTTPS (certificate, who can
reach it); it is a separate authorization and was not started. The redirect
only has to work in the browser of the person authorizing, so the first live
test can run from the server itself if the name resolves there and a
certificate for it is installed.

**B. In the Meta app dashboard.**
1. Use cases → "Manage messaging & content on Instagram" → Customize → **API
   setup with Unified login**.
2. Configure your app → **Create new configuration**.
3. Assets: the Instagram account. Skip the ad account.
4. Permissions: keep `instagram_basic`. Edit permissions → add
   `instagram_manage_insights`. Remove every other permission the dashboard
   lets you remove (`instagram_content_publish`, `instagram_manage_comments`,
   `ads_management`, `ads_read`). Note whether `instagram_manage_messages`
   can be removed.
5. Note the token expiry the preview shows.
6. **Use this configuration**; save the Redirect URL from A exactly; copy the
   Configuration ID.
7. While the app is in development mode: Roles → add the professional
   account as **Instagram Tester**; accept the invitation from that account.

**C. In `.env`, typed by the operator** (never in chat or git; names in
`.env.example`): `GLOWLABS_META_MODE=live`, `GLOWLABS_META_APP_ID`,
`GLOWLABS_META_APP_SECRET`, `GLOWLABS_META_CONFIG_ID`,
`GLOWLABS_META_REDIRECT_URI` (the address from A), `GLOWLABS_META_TOKEN_KEY`,
`GLOWLABS_PUBLIC_BASE_URL` and the HTTPS origin in
`GLOWLABS_ALLOWED_ORIGINS`; `GLOWLABS_COOKIE_SECURE=true`. A key can be made
with:

```powershell
services\backend\.venv\Scripts\python.exe -c "from glowlabs.integrations.meta.crypto import new_key; print(new_key())"
```

**D. The application database is at `0008`;** this slice needs `0015`. The
upgrade needs the owner's authorization ([upgrade-0011.md](upgrade-0011.md)).

**E. First live test** (read-only): connect the tester account, check that
the consent screen lists only the read permissions, sync, compare three
posts' numbers with the Instagram app, disconnect, and remove GlowLabs from
the business portfolio's connected apps. Record what points 1 to 8 above
turned out to be.

Before accounts without a role on the app: advanced access for each
permission through app review, business verification accepted, live mode,
a data-deletion address and a privacy policy that explains deletion.

## How it works

| Part | File |
| --- | --- |
| Meta boundary: interface, live implementation, error mapping | `glowlabs/integrations/meta/api.py` |
| Stand-in for Meta (tests and demos) | `glowlabs/integrations/meta/mock.py` |
| Token encryption (AES-256-GCM) | `glowlabs/integrations/meta/crypto.py` |
| Routes: status, connect, callback, choose account, sync, media, disconnect | `glowlabs/api/routes_instagram.py` |
| Sync job `instagram_sync`, contract `instagram_sync.v1` | `glowlabs/domain/instagram_sync.py`, `glowlabs/worker/instagram_handler.py` |
| Storing a sync, handling a rejected token | `glowlabs/instagram/store.py` |
| Schema | migration `0015`: `meta_oauth_states`, `instagram_connections`, `instagram_media` |

Reused unchanged: sessions, memberships and roles, row-level security, the
job queue, the handler protocol, the usage ledger and the audit trail.
OpenReply `553bd17` was read as a reference for the Unified Login calls
(`lib/meta/oauth.ts`, `lib/meta/client.ts`); no code was copied. Unlike
OpenReply, GlowLabs does not subscribe the account to webhooks, binds the
state to the member and stores it single-use, and checks the granted
permissions with `debug_token` before storing anything.

Permissions: `instagram:read` (every role), `instagram:sync` (owner, admin,
editor), `instagram:connect` (owner, admin: connect, choose account,
disconnect).

**Authorization.** "Connect Instagram" creates a random state, stores only
its SHA-256, valid ten minutes, bound to the member, the organization and the
brand, and sends the browser to Meta. The callback requires that same
member's session; the state row is visible only to the member who created it
(row-level security by user), so another member or another organization
cannot use it. The state is consumed before anything else and cannot be used
twice. Membership and permission are checked again. Then: code → token →
`debug_token` (granted permissions must include `instagram_basic`) → assigned
accounts. One account: connected. Several: the member chooses one. None:
nothing is stored. The callback always answers with a redirect to the brand
page and one word saying what happened.

**Credential.** The token is encrypted with a key from the operator's
configuration, bound to the organization and the brand, before it reaches
the database. It is never returned by the API, written to a job, a result, a
log line or an audit event. The API's database role has no read access to
the token column; only the worker's role does. The worker decrypts it and
hands it to the sync handler on standard input.

**Sync.** One job reads the profile, the media list and, when insights were
authorized, each post's insights. Every number is a value Meta returned or
`null` with a reason: `not_returned_by_api`, `permission_not_granted`,
`not_supported_for_media_type`, `request_failed`. Nothing is estimated and a
missing number is never shown as zero. Stored media is updated in place,
one row per media id. Media files and thumbnails are not downloaded or stored.

**Access removed or expired.** When Meta answers that the token is no longer
valid, the job fails once without retrying, the stored token is deleted and
the brand shows "authorize again".

**Disconnect.** Deletes the stored token, the profile, the stored media and
the imports, cancels a running import and revokes the brand's pending links.
It does not call Meta: no revocation call is documented for this kind of
token. To end GlowLabs' access at Meta, the business removes the app in its
Meta Business settings → connected apps. The page says so.

**Mock mode** (`GLOWLABS_META_MODE=mock`; the demo and test scripts set it
for their own disposable stacks): the authorization page is GlowLabs' own and
says "This is not Meta"; data is invented; rows are marked `source = mock`.
A connection made in one mode is never read through the other.

## Client connection link (2026-12-15)

An agency member with `instagram:connect` presses **Generate client
connection link** on the brand page. The client opens the link in their own
browser, with no GlowLabs account, and authorizes the brand's account.

| Part | File |
| --- | --- |
| Routes: create, list, revoke, inspect, start, result; client path of the callback | `glowlabs/api/routes_instagram_link.py` |
| Storing a grant as the connection (shared by both paths) | `glowlabs/instagram/grants.py` |
| Pages `/connect` and `/connect/result` | `apps/web/src/app/connect/` |
| Schema | migration `0016`: `instagram_invitations`, `instagram_invitation_states`, three lookup functions |

Rules:

- The link is `https://<host>/connect#<secret>`. The secret is random, shown
  once, stored only as SHA-256, and sits in the address fragment, so it
  reaches no server log, proxy log or `Referer`. The page removes it from the
  address bar after reading it. For "Try again" the page keeps a copy in the
  tab's session storage until the link can no longer be used.
- A link is bound to one organization and one brand. It expires (24 hours,
  72 hours or 7 days; 30 days is the database's upper bound), can be revoked,
  and is used up by the first authorization that completes. A brand has at
  most five pending links.
- A denial or a failure leaves the link usable until it expires or is
  revoked. Both sides see what happened.
- Every "Continue to Instagram" creates a **new** state: random, stored as a
  digest, valid ten minutes, single-use, bound to the link and to the browser
  that started it. The browser is recognized by an `HttpOnly`, `SameSite=Lax`
  cookie limited to `/api/v1/meta`; only its digest is stored.
- The callback address is the same one as for members. The state decides the
  path. On the client path no member session is needed or used, even when the
  browser has one. The order is: lock the brand, then the link; check the
  browser; consume the state; check the state's age and that the link is
  still pending; then code, token, permissions and accounts as on the member
  path. Every path takes its locks in that one order (brand, links, states,
  jobs, connection, pending replacement, imports and media).
- A callback from another browser changes nothing and does not use up the
  state. A callback with a used state changes nothing. A browser that lost a
  race for the same link sees "link already used".
- One account: connected. Several: the agency chooses on the brand page.
- **Replacing a connection needs the agency (2026-12-15, migration `0017`).**
  - Brand has no connection, or it is disconnected: the link connects at once.
  - The account authorized is the one already connected: the authorization is
    renewed at once and what was read before is kept.
  - Any other case (another account, or several accounts): the connection is
    not touched. The grant is stored encrypted as a *pending replacement*,
    the link is used up, and the client sees "waiting for the agency". A
    member with `instagram:connect` sees on the brand page who is connected,
    which account was authorized and how many stored media and imports
    approving would delete, then **approves** or **rejects**. A pending
    replacement expires after `GLOWLABS_PENDING_REPLACEMENT_TTL_HOURS`
    (default 72). A newer one supersedes it. Rejecting deletes the stored
    grant.
  - Approval is refused (409) while an import is active, when the connection
    changed since the request, or after expiry. The token moves inside the
    database (`instagram_replacement_apply`); the API's role still cannot
    read it.
  - A member's own authorization from the brand page is unchanged; it revokes
    the brand's pending links and discards a pending replacement.
- Two accounts' data never mix: changing the account deletes what was read
  and stops the old account's running sync or import.
- Before the tenant is known, a link or a state is found only through a
  database function that takes its digest and returns identifiers.
- Audit events of the client path have no user; their actor is `client-link`
  and they name the link. No secret, state, code or token is written.

Who holds the link can connect an account to a brand that has none, or ask
to replace the current one. Expiry, single use, revocation and the agency's
approval bound it.

**Rate limits (2026-12-15).** `inspect`, `start`, `result` and the callback
are limited per client address and per endpoint in total, in the memory of
the one backend process (`glowlabs/api/ratelimit.py`; settings
`GLOWLABS_RATE_LIMIT_*`). `start` is also limited per link in the database
(`GLOWLABS_CLIENT_LINK_STARTS_PER_HOUR`, default 20). A refused request gets
429 with `Retry-After`; the callback redirects to the result page instead. A
refused `inspect` answers before any lookup, so it says nothing about the
link. The client address is the `X-Forwarded-For` entry
`GLOWLABS_TRUSTED_PROXY_HOPS` from the right, else the socket peer. The
default is 0: every request through the web proxy then shares one bucket.
Set it only when every proxy in front overwrites or appends the header
correctly ([pilot-runbook.md](pilot-runbook.md)). The limiter is lost on
restart and is not shared between processes.

## History import (2026-12-15)

**Quick sync (latest 25)** is unchanged. **Import history** is a background
job, kind `instagram_history`, contract `instagram_history.v1`.

| Part | File |
| --- | --- |
| Paging loop, page and result checks, coverage gaps | `glowlabs/domain/instagram_history.py` |
| Storing pages, checkpoint, status changes | `glowlabs/instagram/history_store.py`, `glowlabs/worker/history_worker.py` |
| Routes: start or resume, status and coverage, cancel | `glowlabs/api/routes_instagram_history.py` |
| Schema | migration `0016`: `instagram_imports` |

- The handler reads `GET /{ig-user}/media` page by page and sends each page
  to the worker as it arrives. The worker stores it in one transaction that
  first proves it still owns the job: media, counters and checkpoint
  together. A stopped attempt loses the pages not yet stored; the checkpoint
  only moves with a stored page, so they are read again.
- A media id is stored once per connection. Reading it again updates it. The
  quick sync now updates too and no longer deletes what was stored.
- **Checkpoint.** Meta's documentation says cursors must not be stored,
  because adding or deleting media invalidates them, and it documents
  `since` and `until` on this call. So one attempt follows the cursor, and
  every later attempt or resumed run starts at `until` = the oldest stored
  date plus one second. The media already stored at that second are skipped
  by id and are not counted again or charged to the run's limit, so a resume
  always advances, whatever the limit. A page larger than asked is stored
  whole.
- **Limits.** One run reads at most `GLOWLABS_INSTAGRAM_IMPORT_MAX_ITEMS`
  media (default 2000), or the number the operator typed, then pauses.
  **Resume** continues. Page size `GLOWLABS_INSTAGRAM_IMPORT_PAGE_SIZE`
  (default 25). One attempt may run
  `GLOWLABS_INSTAGRAM_HISTORY_ATTEMPT_TIMEOUT_SECONDS` (default 1800).
- **Rate limit.** The attempt fails as retryable, the import shows
  "waiting", and the next attempt continues from the checkpoint. This holds
  for the media list and for a media's insights call: a page whose insights
  were rate-limited is not stored and is read again.
- **Stale attempt.** An attempt whose token Meta refuses deletes that token
  only if it is still the stored one, not one authorized since.
- **Cancel.** Stops the job. What was stored stays. The import can be resumed.
- **Access removed.** The import fails, the token is deleted, the brand asks
  to authorize again, and the stored pages stay.
- **What the page shows.** Status, percent of the provider's own media count,
  pages, media stored, new, updated and skipped, the oldest date reached, and:

| Gap | Meaning |
| --- | --- |
| `not_exhausted` | The import has not reached the oldest media. |
| `provider_count_mismatch` | Finished, and fewer media stored than the account's own count. |
| `provider_limit_10k` | Meta returns at most the 10,000 most recent media. |
| `insights_older_than_retention` | Media older than two years; Meta keeps media insights up to two years. |
| `insights_permission_not_granted` | Insights were not authorized. |
| `items_skipped` | Media without an id or a date. |
| `never_imported` | Only the quick sync has run. |

  Unavailable metrics are listed by metric and reason with a count.

Facts from Meta's pages read on 2026-12-15 (paraphrased):

| Topic | What the page says | Page |
| --- | --- | --- |
| Media list | Time-based paging with `since` and `until`; at most the 10K most recent media; stories are not included | `D/docs/instagram-platform/instagram-graph-api/reference/ig-user/media` |
| Cursors | Do not store them; additions and deletions invalidate them | `D/docs/graph-api/results` |
| Media insights | Organic only; up to 48 hours late; kept up to 2 years; none for media inside an album; no data comes back as an empty set, not as 0 | `D/docs/instagram-platform/reference/instagram-media/insights` |
| Rate limit | 4800 calls per 24 hours times the account's impressions; header `X-Business-Use-Case-Usage` with `estimated_time_to_regain_access`; codes 4, 17, 32, 613, 80001, 80002 | `D/docs/graph-api/overview/rate-limiting` |
| Token not valid | Codes 190 and 102 | `D/docs/graph-api/guides/error-handling` |
| Permission dependencies | `instagram_basic` depends on `pages_show_list` and `pages_read_user_content`; `instagram_manage_insights` also on `pages_read_engagement` | `D/docs/permissions` |

Not found on an official page: the default and maximum `limit` of the media
list; whether it supports cursors at all (only the generic page describes
them); whether `until` includes its own second; archived media and media
from before the account became professional; an error code for insights of
such media. The first live import must record each.

## Requirements for a live pilot with a client link

Nothing here was done. Items A to E of "Setup that remains" all still apply.

1. **Callback.** One address, for members and clients alike:
   `https://<host>/api/v1/meta/oauth/callback`. Proposed host
   `app.glowlabsia.es`. It must be in the configuration's redirect list and
   equal `GLOWLABS_META_REDIRECT_URI` character for character. Meta checks
   the address against the saved list, exactly in strict mode.
2. **The client must reach GlowLabs.** With a link, the browser that returns
   from Meta is the client's. So `https://<host>/connect`,
   `/connect/result` and `/api/v1/meta/*` must be reachable from the
   client's network over HTTPS with a valid certificate. The first live read
   by the owner could run on the server itself; a client link cannot. This is
   public exposure and needs its own decision and authorization.
3. **Settings.** `GLOWLABS_PUBLIC_BASE_URL=https://<host>`, the same origin
   in `GLOWLABS_ALLOWED_ORIGINS`, `GLOWLABS_COOKIE_SECURE=true`, and the
   `GLOWLABS_META_*` values of item C.
4. **Configuration permissions.** `instagram_basic` and
   `instagram_manage_insights`. Meta's permission page lists
   `pages_show_list`, `pages_read_user_content` and `pages_read_engagement`
   as their dependencies, so expect the configuration to include them. No
   publishing, comment, messaging or ads permission.
5. **Who can authorize.** In development mode, and with standard access, only
   people with a role on the Meta app. A client outside the app's roles
   needs the app in live mode and advanced access for both permissions, which
   means app review and accepted business verification. Until then the pilot
   client must be added to the app (Instagram Tester) and accept.
6. **Database.** Application databases are at `0008`; this needs `0017`.
   The pilot uses its own disposable database
   ([pilot-runbook.md](pilot-runbook.md)).
7. **Before the address is public.** `GLOWLABS_TRUSTED_PROXY_HOPS` set for
   the real proxy chain; the data-deletion and deauthorization callbacks; the
   privacy policy text.
8. **First live import.** A small limit first (for example 50), then compare
   five posts with the Instagram app, then the rest. Record the points listed
   as not found above.

## Demo path

`scripts\demo.ps1 -KeepRunning` runs `scripts\demo_instagram.py` (denied
consent, authorization, a reused state, sync with unavailable metrics,
disconnect, removed access) and `scripts\demo_instagram_link.py` (a link
used from a second browser with no session, denial, authorization, replay,
another browser, revocation, another organization, a history import paused
by a limit and resumed to the end). By hand: see
[sessions/2026-12-15-01.md](sessions/2026-12-15-01.md).

## Limits

Posts only, no stories; no account-level insights; no scheduled sync or
import; no webhook; no deauthorization or data-deletion callback (needed
before accounts outside the app's roles); no token refresh for a 60-day
configuration (the brand is asked to authorize again). The callback address
carries the code and the state, as OAuth requires; both are single-use.
Rate-limit headers are not read yet, so a live rate limit gets the worker's
own backoff, not Meta's stated wait. An import makes one insights call per
media and has no call budget of its own. Media deleted at Instagram stays
stored. Media files and thumbnails are not downloaded.

Schema head is `0017` (`instagram_pending_replacements`, import checkpoint
columns). Downgrade to `0015` is refused while any link, link
state, import, history job or connection made through a link exists.
