# Work packages prepared on 2026-12-15

Status: **prepared, not started**. Nothing here was run against Apify or Meta.
No account was created, no paid run was made and no permission was requested.

Every provider fact below was read on the provider's own pages on 2026-12-15.
Each one carries a label:

- **V**: verified on the official page named next to it.
- **NF**: looked for on official pages and not found. Treat as unknown.

A fact that is not labelled **V** must be checked again before code depends on it.

Earlier packages (comments to inbox, publishing, research and editing) are in
[work-packages-2026-12-14.md](work-packages-2026-12-14.md).

---

## WP-4. Competitor benchmarking with Apify

### Goal

For one brand, the operator names up to five public competitor accounts. GlowLabs
reads their public profile figures and recent Reels through one Apify Actor, with
a hard spending cap per run, and shows them next to the brand's own figures.
Competitor figures and the brand's own figures are never mixed in one number.

### Decision that must come first (owner)

Instagram's terms appear to prohibit automated collection. Apify's terms put the
legal responsibility on the customer:

- General Terms 5.8: the customer is solely responsible for the legality of the
  data. 9.1: Apify is not responsible for the customer's privacy obligations.
  11.1: the customer indemnifies Apify. **V**
  <https://docs.apify.com/legal/general-terms-and-conditions>
- The Actor page says it collects only publicly available data and that public
  data can still be personal data under GDPR. **V**
  <https://apify.com/apify/instagram-scraper>
- Apify's Acceptable Use Policy text: **NF** (the address returned 404).

This package stays blocked until the owner decides, in writing, whether GlowLabs
uses scraped competitor data at all, for which accounts (business accounts only
is the proposal) and with which retention. ADR needed.

### Actors and fields (all maintained by Apify, pay per event) **V**

| Actor | Use | Price per 1,000 results (Free / Starter) |
|---|---|---|
| `apify/instagram-profile-scraper` | Profile figures | $2.60 / $2.30 |
| `apify/instagram-reel-scraper` | Recent Reels of an account | $2.60 / $2.30 |
| `apify/instagram-scraper` | General (posts, comments, search) | $2.70 / $2.30 (Scale $1.90, Business $1.50) |

Prices for Scale and Business on the first two Actors: **NF**.

Proposal: two Actors only, profile and Reel. The general Actor is not needed.

Input fields we would send **V**:

- Profile: `usernames`. `includeAboutSection` is paid-plan only and adds a
  separately priced event (price **NF**): leave it off.
- Reel: `username` (array), `resultsLimit`, `onlyPostsNewerThan`,
  `skipPinnedPosts`, `skipTrialReels`. Leave off `includeSharesCount` (paid plans
  only), `includeTranscript` (charged per audio minute, rate **NF**) and
  `includeDownloadedVideo` (charged per MB, rate **NF**).

Output fields we would store **V**:

| Field | Actor | Note |
|---|---|---|
| `followersCount`, `followsCount`, `postsCount` | Profile | |
| `verified`, `private`, `isBusinessAccount`, `businessCategoryName` | Profile | A private account is skipped. |
| `shortCode`, `url`, `timestamp`, `caption`, `hashtags`, `mentions` | Reel | |
| `likesCount` | Reel | `-1` means the count is hidden. Store as unavailable, reason `hidden_by_owner`. Never as a number. |
| `commentsCount` | Reel | |
| `videoPlayCount` | Reel | The view figure the Actor shows. `videoViewCount` is not in the example output. |
| `videoDuration`, `musicInfo`, `productType`, `isPinned` | Reel | |
| `paidPartnership`, `sponsors` | Reel | |

Known gaps **V** unless marked:

- No reach, saves, shares, watch time or audience data. Those exist only for an
  account that authorized GlowLabs. A competitor comparison is therefore limited
  to plays, likes, comments, posting rhythm and format.
- Counts read without a signed-in session can be lower than what a signed-in
  viewer sees.
- Profile pages give no view counts.
- Carousel children can have `likesCount` and `timestamp` null.
- Name of the transcript output field: **NF**. We do not ask for it.

### Bounded cost

Run parameters, from the "Run Actor" API page **V**
<https://docs.apify.com/api/v2/act-runs-post>:

- `maxTotalChargeUsd`: caps the total charged for every pricing model. This is
  the cap that applies to these Actors. When it is reached the Actor stops and
  nothing above it is charged.
  <https://docs.apify.com/platform/actors/running/actors-in-store>
- `maxItems`: only for pay-per-result Actors. Not relied on.
- `timeout` (seconds): a run that passes it ends as `TIMED-OUT`.
- `memory` (MB, power of two, minimum 128).

Proposed limits per benchmarking run, to be confirmed by the owner:

| Limit | Value | Why |
|---|---|---|
| Accounts per run | 5 | Small pilot. |
| Reels per account (`resultsLimit`) | 30 | About one to three months of posting. |
| Expected results | 5 profiles + 150 Reels | |
| Expected charge on Free | about $0.41 | 0.155 thousand results at $2.60. |
| `maxTotalChargeUsd` | 0.75 | Hard cap, sent with every run. |
| `timeout` | 600 | |
| Runs per brand per week | 1 | Enforced by GlowLabs, not by Apify. |

Free plan **V** <https://apify.com/pricing>: $5 of usage per month, usable on Store
Actors; when it is used up, access is blocked until the next cycle. At the limits
above that is about twelve runs a month.

GlowLabs side: the existing budget service reserves the cap before the run and
settles the amount Apify reports afterwards. A run without a reported charge is
left for reconciliation, as F2-01 already does for AI providers.

### Retention **V** (partly)

Unnamed datasets and runs are deleted when the plan's retention period ends. On
Free, the ten most recent runs are kept for four months. Exact days per paid
plan: **NF**. <https://docs.apify.com/platform/storage/usage>

Proposal: GlowLabs copies the fields in the table above into its own database
when the run ends and never depends on Apify's storage afterwards.

### Design

- New boundary `integrations/apify` with one interface and two implementations,
  live and mock, as for Meta. Tests and demos use the mock.
- New job kind `competitor_benchmark`. Input: brand, up to five usernames, the
  limits above. The handler starts one run per Actor, polls it and returns the
  normalized items. The worker stores them.
- New tables: `competitor_accounts` (per brand), `competitor_snapshots` (profile
  figures per run) and `competitor_media`. Row-level security by organization.
  Every row names the run and the Actor build it came from.
- The Apify token is a server-side setting. It is never returned, logged or
  stored in the database.
- Every figure is a value or an unavailable reason, the same rule as for the
  brand's own media.
- The comparison view states the metric and the window on screen, and says which
  figures do not exist for competitors.

### Acceptance

1. Mocked run: five accounts, 150 Reels, stored once, second run adds only new
   Reels and updates counts.
2. A hidden like count is shown as unavailable, never as -1 or 0.
3. A private or missing account is reported by name and does not fail the run.
4. A run that would pass the cap is stopped by the cap, and the amount stored
   equals what the provider reported.
5. A second run inside the weekly limit is refused before any provider call.
6. Tenant isolation: organization B never sees organization A's competitors.
7. No Apify token in the database, the logs, the audit trail or a response.

### Blockers

1. Owner decision on terms and personal data (above). ADR.
2. An Apify account and token, created and entered by the owner.
3. Confirmation of the limits and the monthly amount.
4. A first live run of one account with `maxTotalChargeUsd` 0.10, to confirm the
   field names and the charge that Apify reports.

---

## WP-5. Meta Ads reporting, read-only

### Goal

A client authorizes one or more ad accounts, separately from the Instagram
connection. GlowLabs reads spend and results per campaign, ad set and ad, links
an ad to the organic Reel it promotes, and shows paid and organic figures side by
side without adding them together. GlowLabs never creates, edits, pauses or
deletes anything in an ad account.

### Authorization

- Permission: `ads_read`. It gives access to the Ads Insights API and has no
  dependencies. **V** <https://developers.facebook.com/docs/permissions>
- A Facebook Login for Business app can have several configurations and show
  them to different users. `ads_read` is supported for user tokens and for
  business-integration system-user tokens. **V**
  <https://developers.facebook.com/docs/facebook-login/facebook-login-for-business>
- So: a second configuration that contains only `ads_read`, with its own
  "Connect ad accounts" button and its own client link. The Instagram
  configuration stays as it is. A client can grant one without the other.
- If the person does not grant every permission the configuration asks for, the
  app receives none. **V** (same page). A one-permission configuration avoids a
  partial grant.
- `ads_management` and `business_management` are **not** requested. Note: Meta's
  own "Measure ad performance data" use case bundles `ads_read`,
  `ads_management`, `business_management`, `pages_read_engagement` and
  `pages_show_list` and marks them as non-removable. **V**
  <https://developers.facebook.com/documentation/development/create-an-app/marketing-api-use-cases.md>
  Whether a configuration with `ads_read` alone can be created in our app must be
  shown in the Meta dashboard. Until then it is unverified.

Access level **V**:

- Marketing API tiers are now called Limited Access (default, development) and
  Full Access. Full Access needs 500 Marketing API calls in 15 days with an error
  rate under 15 percent, and App Review.
  <https://developers.facebook.com/docs/marketing-api/get-started/authorization>
- Reading ad accounts of a business we do not own needs Advanced Access through
  App Review, and Business Verification.
  <https://developers.facebook.com/docs/permissions/reference/ads_read/>
- Whether Business Verification is required for the Full Access tier itself: **NF**.

Until then, a live test is limited to an ad account of a person who has a role on
the GlowLabs app.

### Endpoints

Listing accounts:

- `/{business}/owned_ad_accounts` and `/{business-scoped-user}/assigned_ad_accounts`. **V**
  <https://developers.facebook.com/docs/marketing-api/business-asset-management/guides/ad-accounts>
- `/me/adaccounts` and `/{business}/client_ad_accounts`: reference pages returned
  404. **NF**. Whether `ads_read` alone can list a client's accounts: **NF**. This is
  the first thing the live test must settle.

Reading results, `GET /act_{id}/insights` **V**
<https://developers.facebook.com/docs/marketing-api/reference/ad-account/insights/>:

- `level`: `account`, `campaign`, `adset`, `ad`.
- `time_range` `{since, until}`; `time_increment` 1 to 90, `monthly` or `all_days`.
- `breakdowns`: `publisher_platform`, `platform_position`, `impression_device`.
- Fields present in the reference: `spend`, `impressions`, `reach`, `frequency`,
  `clicks`, `inline_link_clicks`, `ctr`, `cpm`, `cpc`, `actions`, `action_values`,
  `video_play_actions`, `purchase_roas`, `website_purchase_roas`,
  `attribution_setting`.
- `video_thruplay_watched_actions`: not in the field table read (only
  `cost_per_thruplay` is). **NF**. Do not depend on it before a live answer shows it.
- Large reads: `POST /insights` returns a `report_run_id`; poll `async_status`
  and `async_percent_completion`; then `GET /{report_run_id}/insights`. **V**
  <https://developers.facebook.com/docs/marketing-api/insights/best-practices/>

### Field coverage proposed for the first version

| Level | Fields | Breakdown |
|---|---|---|
| Campaign, ad set, ad | `spend`, `impressions`, `reach`, `frequency`, `clicks`, `inline_link_clicks`, `ctr`, `cpm`, `cpc` | none |
| Ad | `actions`, `action_values` (stored as returned, by action type) | none |
| Ad | `video_play_actions` | none |
| Ad set | `attribution_setting` | none |
| Ad | the fields of the first row | `publisher_platform` (to isolate Instagram) |

Daily rows (`time_increment` 1). Currency is stored with every amount, taken from
the ad account, never assumed.

### Attribution

- Announced by Meta: from 2026-01-12 the `7d_view` and `28d_view` windows are no
  longer returned. Kept: `1d_click`, `7d_click`, `28d_click`, one-day engaged
  view, `1d_view`. **V**
  <https://developers.facebook.com/blog/post/2025/10/16/ads-insights-api-metric-availability-updates/>
- The reference page still lists `7d_view` and `28d_view`. The two official pages
  disagree. Treat the reference as out of date and confirm with a live read.
- Reads use `use_unified_attribution_setting=true`, so every figure follows the
  ad set's own setting and matches Ads Manager. **V** The setting is stored with
  the rows and shown next to every conversion figure.
- GlowLabs does not re-attribute and does not sum conversions across ad sets
  with different settings. It shows them per setting.
- History: totals reach back 37 months; a start date before that returns error
  3018. Unique-count breakdowns and hourly breakdowns are limited to 13 months.
  **V** (same announcement and the reference page)

### Linking paid and organic

- AdCreative fields: `effective_instagram_media_id`, `source_instagram_media_id`,
  `instagram_permalink_url`, `effective_object_story_id`. **V**
  <https://developers.facebook.com/docs/marketing-api/reference/ad-creative/>
- On the media side: `like_count` and `comments_count` exclude promoted
  engagement; media insights are organic only. **V**
  <https://developers.facebook.com/docs/instagram-platform/reference/instagram-media>
- So an ad row joins to a stored `instagram_media` row through
  `source_instagram_media_id`. Paid and organic stay in separate columns. An ad
  whose media is not in the brand's stored media is shown as "not matched", with
  its permalink.

### Rate limits **V**

<https://developers.facebook.com/docs/marketing-api/overview/rate-limiting>

- Ads Insights, per ad account per hour: Limited tier 600 + 400 per active ad;
  Full tier 190,000 + 400 per active ad; both minus 0.001 per user error.
- Header `X-FB-Ads-Insights-Throttle` with `app_id_util_pct`, `acc_id_util_pct`
  and `ads_api_access_tier`. Errors: code 4 with subcode 1504022, and codes
  80000 to 80014.
- The job reads the header after every call and pauses itself before 80 percent,
  with the same checkpoint and resume model as the Instagram history import.

### Known gaps **V**

<https://developers.facebook.com/docs/marketing-api/insights/breakdowns>

- Breakdown values are estimated.
- Off-Meta conversion metrics are dropped or unlabelled with some breakdowns
  (region, DMA, hourly, action device, product id). The first version does not
  use those breakdowns.
- iOS 14.5 and later: non-inline conversions cannot be aggregated across iOS
  14.5 campaigns and others.
- From 2026-08-06, `impression_device`, `frequency_value` and audience-timezone
  hourly breakdowns can need an account opt-in or an asynchronous job.
- The list of estimated and in-development metrics: **NF** (page returned 404).
- Data delay figures for ads insights: **NF**.

### Design

- Same boundary pattern: `integrations/meta/ads.py` with a live and a mock
  implementation. It contains read calls only.
- New tables: `ad_connections` (one per brand, own encrypted token, own
  configuration id, unreadable by the API's database role), `ad_accounts`
  (chosen by the operator from those the authorization covers), `ad_entities`
  (campaign, ad set, ad, creative link) and `ad_insights_daily`.
- New job kind `ads_sync`, with checkpoints per account and date range.
- The client link flow built on 2026-12-15 is reused with a `purpose` of
  `ads`, pointing at the second configuration.
- The ad token is never used for Instagram calls and the Instagram token is never
  used for ads calls.

### Acceptance

1. Mocked authorization of two ad accounts; the operator selects one; only that
   one is read.
2. A sync stores daily rows, is idempotent, resumes after an interruption and
   pauses on a throttle header.
3. Every conversion figure is shown with its attribution setting. Rows with
   different settings are not summed.
4. An ad that promotes a stored Reel shows paid and organic figures in separate
   columns. An unmatched ad is listed as unmatched.
5. Revoked access ends in "authorize again" and deletes the token.
6. Tenant isolation, and separation of the two tokens, proven by tests.
7. No write call exists in the module (a test asserts the HTTP methods used).

### Blockers

1. A second Facebook Login for Business configuration with `ads_read` only. It
   must be shown possible in the Meta dashboard.
2. Advanced Access for `ads_read` through App Review, and Business Verification
   (under review, as reported by the owner).
3. A live read by a person with a role on the app, to settle: which endpoint
   lists the accounts with `ads_read` alone, which attribution windows are
   returned today, and whether `video_thruplay_watched_actions` exists.
4. The HTTPS callback address, shared with the Instagram connection.
