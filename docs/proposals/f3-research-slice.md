# F3 proposal — research slice: references, runs, observations, briefs

Status: **proposal, version 1, for review before the next implementation
session. Nothing is implemented, activated, called or spent.** Written
2026-12-02. Covers the offline part of F3-01, F3-02 and the brief part of
F3-04. Source of direction: "Product direction — 2026-12-01" in
`DECISIONS.md` and "Integration acceptance additions" in `BACKLOG.md`
(F3-01 criteria 1 to 9 stay as recorded; this text refines, never replaces).

## Gate

`BACKLOG.md`: F3-01 is BLOCKED (depends on F2-06/B06); F3-02 and F3-04 follow
it. This slice also needs F2-01 (job input, per-kind validation, usage
contract, provider interface and fake), which was implemented offline in
session 2026-12-02-01 under a narrow owner exception (ADR-026) and awaits
review; migration `0012` is taken. **No step of this proposal starts until
the owner says so.** Steps R1 to R7 below are offline; R8 (a live collector)
is a separate authorization with a spending limit.

## Scope

In: per-brand research settings; on-demand runs and a cadence definition;
immutable Reel observations with provenance; four separately defined
measures; evidence to brief with human review; per-organization metering
through the existing budget ledger plus a separate customer allowance.

Hard exclusions of this proposal and of steps R1 to R7: **no scheduling
activated** (the tick is specified, built last, off by default); **no Apify
call**, no Apify credential entered, read or stored; **no Meta connection
and no OAuth link generated or sent** (F5-01 unchanged: link scoped to
organization and brand, consent bound to both, publication needs human
approval); **no editing engine** (the partner's editing skill is pending,
F4); **no pricing or billing** (no price, included amount, renewal or plan
tier in code or defaults); nothing published; no audiovisual analysis
(F3-03); no real AI provider (F2-02).

Preserved direction: the Apify credential is managed internally by GlowLabs;
customers supply no token; usage and limits are tracked per organization;
internal provider cost is kept separate from customer allowances.

## Contracts today (read 2026-12-02) and what this slice adds

| Area | Today | Addition |
| --- | --- | --- |
| Job kinds | `brand_snapshot`; F2-01 adds `structured_summary` and `jobs.input` | `research_collect`, `research_brief` |
| Job idempotency | `UNIQUE (organization_id, kind, idempotency_key)`, key 8..128 chars, `request_hash` conflict | reused unchanged for runs (section 2) |
| Roles | `owner, admin, editor, reviewer, viewer`; no operator role in `domain/permissions.py` | `research:read`, `research:configure`, `research:run`, `brief:write`, `brief:review`; operator surface is a dependency (decision 2) |
| Budgets | per organization, category (`research` exists), optional provider, calendar month, one currency; reserve, dispatch marker, settle/release, `reconciliation_required`; visible to tenant `owner`/`admin` (`budget:read`) | reused as the **internal provider cost** ledger; visibility conflict in decision 3 |
| Customer allowance | does not exist | new unit ledger, no currency (section 4) |
| Goals | `domain/goals.py`: metric, data source, baseline or reason, target; outcome metrics refuse `instagram_insights` | a brief's evaluation method points at one goal and obeys the same rules |

## 1. Reference accounts and niche settings per brand

`brand_research_settings` (one row per brand) and `research_sources` (many).

| Field | Rule |
| --- | --- |
| reference handle | Instagram username, stored lower-case without `@`; 1..30 chars of `a-z 0-9 . _`; URLs are parsed to a handle or refused; unique per brand |
| niche term | `kind` = `hashtag` or `keyword`; hashtag without `#`, no spaces, 1..100 chars; keyword 1..80 chars; unique per brand and kind |
| language | BCP 47 primary tag from an allow-list, or null with "any" |
| region | ISO 3166-1 alpha-2, or null with "any"; **a filter request, not a guarantee** (availability OPEN, O7) |
| limits per brand | `max_references`, `max_niche_terms`, `max_items_per_source`, `max_items_per_run`: required integers with an upper bound set by installation configuration; no default amount is assumed by code |
| source state | `active` or `paused`; removal is a soft delete so past observations keep their query |

Acceptance:

1. `research:configure` (proposed: owner, admin, editor) creates, edits,
   pauses and removes sources and limits; `research:read` (all roles) lists
   them; reviewer and viewer get 403 on every write.
2. Invalid handle, term, language, region, duplicate, or a count above a
   limit returns 422 with a per-field code; unknown fields are rejected.
3. A post URL or free text as a handle is refused; nothing is fetched to
   "check" a handle (no network).
4. Tenant B gets 404 for A's settings and sources and cannot attach a source
   to A's brand (row level security, composite keys); which brand follows
   which handle is tenant data, never shared across organizations.
5. Every change is audited with actor, brand and before/after.

## 2. Runs: on demand and cadence

**This proposal activates no scheduler.** The rules below must be accepted
before any scheduling code exists.

`research_runs`: one row per run; it owns one job of kind `research_collect`.

### 2.1 Cadence, time, missed runs, duplicates

`brand_research_schedules`, one per brand: `cadence` (`off`, `daily`,
`weekly`), `local_time` (HH:MM), `weekday` (weekly only), `timezone` (IANA
name, validated against the zone database), `paused_at`, `paused_by`.

| Rule | Definition |
| --- | --- |
| "Daily at 09:00" | 09:00 wall-clock time in the schedule's zone on each local date. The **window** is that local date (weekly: the local date of the chosen weekday) |
| DST | a skipped local time (spring) runs at the first valid instant after the gap; a repeated one (autumn) runs at its first occurrence only. One window per local date, so neither yields two runs |
| Zone or time changed | never adds a run to a window that already has one |
| Who schedules | GlowLabs, not Apify schedules: a run needs an organization and a reservation before it starts |
| Server off (one Windows PC) | when the worker starts or wakes it looks only at the **most recent** due window of each active schedule. No run yet and within the grace period (proposed: daily 12 h, weekly 48 h): one catch-up run, trigger `scheduled`, flagged `late`. Outside it: history row `skipped_missed`, nothing collected. Older missed windows: never backfilled; one summary row with the count |
| Pause, resume | pause stops new scheduled runs at once and leaves a running run alone; resume never runs windows that passed while paused |
| Duplicate prevention | scheduled idempotency key `research:<brand_id>:<cadence>:<window>` sent through the existing `queue.submit_job`: its unique constraint makes a second tick, a second worker or a restart a no-op. Manual runs carry the client's own key, as jobs do today |
| One active run per brand | partial unique index on `research_runs (brand_id)` for non-final statuses. Manual while active: `409 research_run_active` with the run id; a scheduled window is recorded `skipped_active_run` |
| Reservation reuse | the reservation `operation_key` derives from the run id, so a retried attempt reuses its reservation (budgets rule 2) |

### 2.2 Run history

Visible per brand to `research:read`: status (`queued`, `running`,
`succeeded`, `partial`, `failed`, `cancelled`, `refused_limit`,
`skipped_missed`, `skipped_active_run`), trigger (`manual`, `scheduled`),
who (user, or `scheduler`), window, started and finished, per-source counts
(requested, collected, new Reels, new observations, rejected items), units
consumed from the allowance, error code. Provider cost is on the run but
shown to the operator only (section 4).

Acceptance:

1. With cadence configured and the scheduler setting unset (the default), no
   run is ever created by time passing.
2. Pure function `due_window(schedule, now)` tested for: an ordinary day,
   both DST transitions, a zone without DST, weekly across a year boundary,
   zone change mid-day.
3. Missed runs, controlled clock: off for 3 days yields at most one catch-up
   and one summary row.
4. Two concurrent ticks for one window create one job and one run.
5. Manual while active: 409, no job, no reservation, no allowance change.
6. Pause/resume behave as stated; both are audited.
7. Cancelling uses the existing job cancellation; written observations stay,
   the run ends `cancelled`, open reservations close by the existing trigger.
8. History shows every refused, skipped or failed run with a reason, never a
   silent gap; tenant B sees none of A's history.

## 3. Reel observations

`reels`: one row per organization, brand and Instagram shortcode (identity,
canonical URL, owner handle, `published_at` nullable).
`reel_observations`: append-only, one row per Reel per collection. Updates
and deletes are refused by the database; a new collection writes a new row,
so growth between collections is computable.

Provenance, all required: `provider`, `actor_or_endpoint`,
`actor_build` (nullable with reason when the provider does not report it),
`research_run_id`, `provider_run_id` (nullable for the fake), `source_url`,
`collected_at` (UTC, time the item was received), `query_kind`
(`reference` or `niche`) and `source_id` (the exact handle or term),
`raw_item_hash`, `collection_context` (for example `logged_out`).

Metrics, each nullable **with a reason column**: `views`, `plays`, `likes`,
`comments`, `shares`, `duration_seconds`, plus `caption`, `audio_title`,
`audio_is_original`. Reasons: `not_provided`, `hidden_by_owner`,
`not_requested`, `provider_value_invalid`, `not_applicable`. A provider
sentinel (for example a negative like count) is stored as null with a
reason, **never as zero and never as the sentinel**. Zero is stored only
when the provider reported zero.

### Four measures, defined separately

| Measure | Definition | Needs | Not computable when |
| --- | --- | --- | --- |
| Raw popularity | the absolute counts of one observation, shown with `collected_at` | one observation | that metric is null (reason shown) |
| Relative performance | the Reel's metric divided by the **median of the same account's own baseline**: its other Reels published in the 90 days before, each at least 7 days old when observed (proposed values) | at least 8 baseline Reels with that metric, and the Reel itself at least 7 days old | `insufficient_data` (fewer than the minimum), `not_mature` (too young), metric null; niche-only Reels whose account was never collected |
| Fresh trend | recency (published within 14 days, proposed) **and** velocity: metric change per hour between two observations of the same Reel at least 12 h apart | `published_at` and two or more collections | `single_observation` (always the case after a first run), `published_at` null, gap too short |
| Niche relevance | which configured terms of the brand match the caption or hashtags, and the language match; a list of matched terms, not a score | caption | caption null; independent of every count |

Rules: the four are stored and shown separately, never blended into one
score. A judged relevance or "why it performed" is a labelled hypothesis
(section 4), not a measure. No measure states causality. Every value
records its inputs (observation ids, baseline size, parameters version).

Acceptance:

1. An observation missing a provenance field is refused by the database.
2. Collecting a Reel twice gives two observations and one Reel; a replay of
   the same run (same `raw_item_hash`) adds nothing.
3. Hidden like count fixture: `likes` null, reason `hidden_by_owner`; no
   zero and no negative anywhere, also in exports.
4. Relative performance: 7 and 8 baseline Reels give `insufficient_data` and
   a value (median checked by hand); a 2-day-old Reel gives `not_mature`.
5. Fresh trend is `single_observation` after one run and a value after a
   second fixture run; negative velocity is kept as reported.
6. Huge counts with no matching term: high raw popularity, empty niche
   relevance, shown as such and not ranked as relevant.
7. Captions are untrusted text: stored and rendered as data, never followed
   as instructions in section 4.
8. Tenant B cannot read A's Reels, observations or measures; cross-tenant
   sharing of public observations is not built (decision 8).

## 4. Evidence to brief, human review, metering

### 4.1 Workflow

Observation set → analysis → brief draft → human review → stops there.

| Stage | Definition |
| --- | --- |
| Observation set | explicit list of observation ids chosen by a user or a saved filter; frozen when the analysis starts |
| Analysis (`research_analyses`) | three lists kept apart: `facts` (each cites observation ids and a measure), `hypotheses` (labelled as such, with what would confirm each), `missing_evidence` (each not-computable state or null reason that limits the conclusion) |
| Brief (`content_briefs`, `content_brief_versions`) | hook; ordered beats; suggested shots; CTA; cited observations; an **evaluation method tied to one brand goal** (goal id of the same brand, its metric and data source, what is compared and when). No outcome metric may be promised from engagement data (`goals.py` rule) |
| Review states | `draft`, `needs_changes`, `approved`, `rejected`. `draft → needs_changes / approved / rejected`; `needs_changes → draft` as a new version; approval binds to one exact version; editing an approved brief creates a new unapproved draft; `rejected` is final. Reviewer, time and comment recorded |
| Publication | **none**: no publish state, no schedule, no Meta call. An approved brief is an input for a person |
| Generation | job kind `research_brief` through the F2-01 provider interface, fake only in this slice |

### 4.2 Metering and budget controls

Two ledgers, never derived from each other:

| | Internal provider cost | Customer allowance |
| --- | --- | --- |
| Record | existing budget, category `research`, provider `apify`, reservations and ledger | new `research_allowances` and `research_allowance_ledger` |
| Unit | currency, as the provider reports it | collected items (proposed unit), no currency |
| Set by | operator | operator; future plan configuration |
| Seen by | operator only | the organization's users |
| Unknown value | `null`, held as `reconciliation_required` | units stay held until reconciled |

Before a run: estimate = active sources × per-source item limit, capped by
`max_items_per_run`; reserve the units in the allowance and the cost
estimate in the budget (units × an operator-configured rate; **no rate
exists in code**), atomically. **Hard stop**: if either is missing or
insufficient the run is refused (`refused_limit`, plain message); nothing is
queued or dispatched ("no budget means no permission to spend"). A live
adapter would also pass the reserved amount as the provider's per-run cap
(C5). After the run: settle with the reported cost or keep
`reconciliation_required`; consume the units collected, release the rest.

Customer sees: allowance, used, held, remaining, per-run units, refusal
reason. Operator only: provider, actor, provider run id, cost, rate, budget,
reconciliation. No tenant-role response contains a provider cost amount.

Acceptance:

1. Every fact cites existing observations of the same brand; an uncited
   statement can only be stored as a hypothesis.
2. A brief without hook, beats, CTA or evaluation goal cannot be approved
   (`evaluation_goal_required`); a goal of another brand is refused.
3. Transitions outside the list return 409; approving version 2 does not
   approve version 3; all transitions audited.
4. No code path from `approved` reaches any external system.
5. Two concurrent runs that together exceed the allowance, or the budget:
   exactly one is accepted.
6. Limit reached: `refused_limit`, no job, no reservation, message in
   English and Spanish; a scheduled window records it once.
7. Fake collector reporting no cost: cost null with a reason, reservation
   `reconciliation_required` if dispatched; never zero.
8. No tenant role can read provider cost through any endpoint; tenant B
   cannot read A's allowance.
9. No constant in code or migration holds a price, included amount or plan.

## 5. Implementation sequence (offline first)

A `ResearchCollector` protocol (`check_availability`, `collect`) mirrors
`AIProvider`: typed errors, usage null with a reason, a deterministic
`FakeCollector` driven by fixture files, selected by a setting that is unset
by default.

| Step | Content | Depends on |
| --- | --- | --- |
| R1 | settings and sources: schema, API, permissions, validation, labels | F1 only |
| R2 | `ResearchCollector`, `FakeCollector`, fixtures (hidden likes, missing fields, duplicates, provider error, partial result, hang) | F2-01 S4 as the pattern |
| R3 | `research_collect` job kind, runs, Reels, observations, manual trigger, history | F2-01 S1 to S3 |
| R4 | allowance ledger, budget reservation around a run, refusal path, operator/customer views | R3, decisions 2 and 3 |
| R5 | the four measures as pure functions with recorded inputs | R3 |
| R6 | analysis and brief (`research_brief` kind, fake provider), review states | F2-01 S5, R5 |
| R7 | schedule storage and `due_window` (pure, tested); the tick behind a setting that stays unset | R3, decision 4 |
| R8 | **not in this slice**: live collector, one authorized run with a spending limit | F3-01 unblocked, O1 to O10, owner authorization |

Expected migrations (names only; F2-01 takes `0012`):
`0013_research_settings`, `0014_research_runs`, `0015_reel_observations`,
`0016_research_allowances`, `0017_research_briefs`,
`0018_research_schedules`. Each additive; downgrade refuses while rows
exist (ADR-021 pattern).

Open records this depends on: ADR-025 (still PROPOSED); F2-01 decisions 1
and 4; F0-08 for any real provider; B06 for F3-01. Secret storage and
rotation for the managed credential (F3-01 criterion 2) is not designed here.

## Official sources checked on 2026-12-02

Read through an automated page reader that summarises; exact wording,
numbers and dates must be re-read by a person before any is relied on.

| # | Claim as read | URL |
| --- | --- | --- |
| C1 | An Instagram Reel scraper Actor exists, listed as developed by Apify; pay-per-event; inputs `username` (handles, profile or Reel URLs), `resultsLimit`, `onlyPostsNewerThan` and others; sample output includes `shortCode`, `url`, `caption`, `hashtags`, `likesCount`, `commentsCount`, `videoViewCount`, `videoPlayCount`, `timestamp`, `videoDuration`, `musicInfo`, `ownerUsername`; shares only as a paid option; public content only; collected from the logged-out page, so counts may be lower; metrics are a snapshot | https://apify.com/apify/instagram-reel-scraper |
| C2 | Its changelog has dated entries (latest read: 2026-11-25) and no version or build numbers | https://apify.com/apify/instagram-reel-scraper/changelog.md |
| C3 | An Instagram hashtag scraper by Apify takes `hashtags`, `keywordSearch`, `resultsType` (posts or reels, one per run), `resultsLimit`; a hidden like count is returned as `-1`; free usage covers only the first results page | https://apify.com/apify/instagram-hashtag-scraper |
| C4 | Plans as listed: Free 0 USD with 5 USD usage, Starter 19 USD, Scale 199 USD, Business 999 USD; pay-per-event is the common Store model; exceeding prepaid usage on Free blocks access until the next cycle | https://apify.com/pricing |
| C5 | Run Actor accepts `maxItems`, `maxTotalChargeUsd` ("cap the total amount charged for all pricing models"), `build`, `timeout`, `webhooks`; no tagging or customer parameter was seen in the part read | https://docs.apify.com/api/v2/act-runs-post |
| C6 | A run object carries `usageTotalUsd`, `usageUsd`, `chargedEventCounts`, `eventUsage`, `pricingInfo.pricingModel`, `buildNumber`, `meta.origin`; figures can be preliminary right after completion | https://docs.apify.com/api/v2/actor-run-get |
| C7 | Pay-per-event: by default the developer bears platform usage; the cap is per run, not per account; at the cap charging stops and the run is aborted | https://docs.apify.com/platform/actors/publishing/monetize/pay-per-event |
| C8 | Apify schedules: cron, timezone setting, DST supported (no detail), new schedules start disabled; catch-up of missed runs not described | https://docs.apify.com/platform/schedules |
| C9 | Token as `Authorization: Bearer` (recommended) or `token` query parameter; token scopes not described on this page | https://docs.apify.com/api/v2 |
| C10 | Platform usage = compute units, data transfer, proxy, storage operations; per-run usage shown in Console | https://docs.apify.com/platform/actors/running/usage-and-resources |
| C11 | Apify General Terms (effective 2026-07-09 as read): the customer is solely responsible for the legality of the data; must ensure no third party uses the account; no sublicensing | https://docs.apify.com/legal/general-terms-and-conditions |
| C12 | Business Discovery: reads another **Business or Creator** account by username, from the app user's own professional account; token needs `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement`; examples `followers_count`, `media_count`, media `like_count`, `comments_count`, `view_count`; age-gated accounts not returned; `media_url` omitted in some cases | https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery and https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery |
| C13 | Hashtag search: needs App Review for "Instagram Public Content Access" and `instagram_basic`; 30 unique hashtags per rolling 7 days per account; `top_media` lists photos, videos, carousels, with Reels added from 2027-02-16; from that date at most 200 results | https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/hashtag-search |
| C14 | IG Media: `view_count` "available for Business Discovery API only"; `like_count` omitted when the owner hides likes | https://developers.facebook.com/docs/instagram-platform/reference/instagram-media |
| C15 | oEmbed is for embedding only; extracting or persisting its metadata, including for analytics, is prohibited; 1,000 requests per hour | https://developers.facebook.com/docs/instagram-platform/oembed |
| C16 | Serving accounts the developer does not own needs Advanced Access, App Review and Business Verification; Business Discovery and Hashtag Search fall under Platform Rate Limits | https://developers.facebook.com/docs/instagram-platform/overview and https://developers.facebook.com/docs/graph-api/overview/rate-limiting |
| C17 | Meta Platform Terms (served in Spanish, "last updated 3 February 2026"): cover data obtained through the Platform; no clause on scraping was identified in the text read | https://developers.facebook.com/terms/dfc_platform_terms/ |

Not retrieved: Instagram Terms of Use (`help.instagram.com/581066165581870`
returned only a heading, twice; `instagram.com/legal/terms/` redirects
there); `docs.apify.com/platform/actors/running/actors-in-store` (404);
Apify "Actor Terms and Conditions" (referenced, not located).

## Open / unverified

| # | Item | State |
| --- | --- | --- |
| O1 | Price per Reel: the Actor page shows "from $1.00 / 1,000 reels" and its README $2.60 (Free) and $2.30 (Starter) per 1,000; add-ons priced separately | OPEN, figures conflict; read the pricing tab in the account |
| O2 | Whether platform usage is charged on top for this Actor | OPEN (C7 gives only the general default) |
| O3 | Meaning and reliability of `videoViewCount` vs `videoPlayCount`; which maps to `views` | OPEN; needs a real authorized sample |
| O4 | Pinning an Actor build so results are reproducible; the changelog shows no versions | OPEN |
| O5 | Per-customer attribution inside one Apify account: per-run cost fields exist (C6); no run tag was seen (C5, page read in part), so attribution = GlowLabs storing the provider run id per organization | UNVERIFIED beyond that |
| O6 | Finding a dispatched run again by our own identity (budgets rule 6) | OPEN; until answered, an unknown outcome becomes `reconciliation_required` |
| O7 | Language and region filtering of niche results | OPEN; no page read states it |
| O8 | Whether Apify's terms allow one account to serve several GlowLabs customers (C11) | OPEN; needs the owner or counsel, and the Actor Terms |
| O9 | Instagram Terms of Use on automated collection of public data; legal basis for storing captions and handles (personal data) | OPEN; page not retrieved. Unverified, from general knowledge: those terms restrict automated collection without permission |
| O10 | Official API as a source: needs a connected professional account, App Review and Business Verification (C12, C13, C16); cannot read personal accounts; approval not requested | OPEN; depends on F5-01, not on this slice |
| O11 | Platform Rate Limit numbers for Business Discovery | UNVERIFIED, not read |
| O12 | IANA zone data for Python on Windows (the `tzdata` package) | unverified, from general knowledge; check in R7 |
| O13 | Whether `usage_events` can hold provider units | not checked in this session |
| O14 | Apify account plan, balance and the tentative 20 USD/month | OPEN, as recorded in `DECISIONS.md` |

## Decisions needed from the owner

1. **Gate**: may R1 start before F2-01, and R2 to R7 before F3-01 unblocks?
2. **Operator**: no operator role exists. Who is it (installation-level
   role, or the owner's organization) and where are credential and rate set?
3. **Budget visibility**: tenant owners and admins read budgets today. Make
   `research` budgets operator-only (proposed), tenants see the allowance?
4. **Cadence**: values (`daily`, `weekly`), who sets and pauses it
   (proposed: owner, admin), grace 12 h / 48 h, no backfill.
5. **Allowance unit**: collected items (proposed), runs or sources; should a
   refused scheduled run notify someone?
6. **Measure parameters**: 90-day baseline, 7-day maturity, minimum 8
   Reels, 14-day recency, 12 h minimum gap.
7. **Review**: who approves (proposed: owner, admin, reviewer); may authors
   approve their own brief; is a goal mandatory for approval?
8. **Shared public research** across organizations (`MASTER_SPEC.md`: "when
   permitted"): out of this slice (proposed) or designed now?
9. **Retention** of observations, captions and raw items; deletion requests.
10. **Source** once O8 to O10 are answered: Apify, official API, or both.
