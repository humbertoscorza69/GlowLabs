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
missing number is never shown as zero. The stored media is the last sync,
not a history. Media files and thumbnails are not downloaded or stored.

**Access removed or expired.** When Meta answers that the token is no longer
valid, the job fails once without retrying, the stored token is deleted and
the brand shows "authorize again".

**Disconnect.** Deletes the stored token, the profile and the synced media.
It does not call Meta: no revocation call is documented for this kind of
token. To end GlowLabs' access at Meta, the business removes the app in its
Meta Business settings → connected apps. The page says so.

**Mock mode** (`GLOWLABS_META_MODE=mock`; the demo and test scripts set it
for their own disposable stacks): the authorization page is GlowLabs' own and
says "This is not Meta"; data is invented; rows are marked `source = mock`.
A connection made in one mode is never read through the other.

## Demo path

`scripts\demo.ps1 -KeepRunning` runs `scripts\demo_instagram.py`: denied
consent, authorization, a reused state, sync with unavailable metrics,
disconnect, removed access. By hand: **Brands → Café Lumen → Instagram
(read-only) → Connect Instagram**, choose an answer on the stand-in page,
then **Read profile and recent posts**.

## Limits

Posts only, no stories; 25 most recent; no account-level insights; no
history of earlier syncs; no scheduled sync; no webhook; no deauthorization
or data-deletion callback (needed before accounts outside the app's roles);
no token refresh for a 60-day configuration (the brand is asked to authorize
again). The callback address carries the code and the state, as OAuth
requires; both are single-use. Rate limits are handled by failing the job as
retryable; usage headers are not read yet.

Schema head is `0015`. Downgrade to `0014` is refused while any connection,
state or sync job exists.
