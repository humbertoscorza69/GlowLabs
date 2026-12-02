# Evidence → Brief: the offline slice

Status: **implemented, awaiting independent review.** A person can ask for a
brief for one goal of a brand, open it and reopen it later, in the browser.

**Everything in it is synthetic.** The observations are invented sample
data, the same for every brand. The brief is a fixed template filled with
the brand's name and the chosen goal by the built-in **fake** provider. No
AI writes it, nothing is collected from Instagram, and no provider is
called. It exists to judge the *format* of a brief and to exercise the
platform (queue, permissions, validation, usage ledger). Its advice is not
advice.

Not part of this slice: live Claude or Codex execution, Instagram Skills,
audiovisual analysis, Apify, Meta, editing. They stay in their phases.

## Demo path (about five minutes)

Needs the demo stack, which switches the fake provider on:
`scripts\demo.ps1 -KeepRunning` (see [demo-vs01.md](demo-vs01.md)). The
script already creates the goal below and one brief, and prints its address.

1. Sign in as `owner@aurora.test`. **Brands** → **Café Lumen**.
2. **Goals**: the goal **Saturday tasting bookings** exists (type Sales,
   metric Custom "Tasting bookings per month", source Entered by hand,
   12 → 20). To make your own: New goal, fill it in, **Create goal**.
3. **Briefs (synthetic preview)**: choose the goal under "Goal for the
   brief" and press **Generate synthetic brief**.
4. The job page opens and finishes in a second or two. Read, top to bottom:
   the goal, the six invented observations, what they show, the two
   hypotheses, what is missing, then the brief (hook, beats, shots, call to
   action) and "How to measure the result".
5. Back on the brand page, **Earlier briefs** → **Open brief** reopens it.

Feedback worth collecting from the owner and the partner (about the format;
the words are template text):

| Part | Questions |
| --- | --- |
| Hook | Is "seconds, what is seen, text on screen" the right shape? Is two seconds the right unit? What is missing to shoot it (sound, first spoken word)? |
| Beats | Is an ordered list with a time range per beat usable on a shoot? Too many or too few beats? |
| Shots | Is a shot list at this level useful, or should it say lens, light, location, who is in frame? Should each shot point at a beat? |
| Call to action | Are "spoken / on screen / leads to" the right three parts? Who confirms the destination? |
| Measurement | Is it clear that bookings are counted on their own and that views and likes are only diagnostics? Is 14 days before and after a sensible window? |
| Evidence and hypotheses | Is it clear which lines are observations and which are guesses? Is "why it may be wrong" useful or noise? |
| Language | The brief's own text is English only. Should a brief follow the brand's language? |

## What exists

| Piece | Where |
| --- | --- |
| Job kind `evidence_brief`, result contract `evidence_brief.v1`, validator | `glowlabs/domain/brief.py` |
| The synthetic evidence set `synthetic_reels_coffee.v1` | `glowlabs/domain/synthetic_evidence.py` (pinned by a test to [the example](examples/synthetic-brief-v1.json)) |
| The fake's template | `glowlabs/domain/brief_template.py` |
| Handler (one provider call per attempt) | `glowlabs/worker/brief_handler.py` |
| Allowed job kind | migration `0013` |
| Web: request and list on the brand page; readable result on the job page | `components/briefs.tsx`, `components/brief-result.tsx` |

It reuses, unchanged: the job queue and its retries, tenant isolation
(row-level security), the roles of a snapshot job, the handler protocol, the
usage ledger and the audit trail.

## Requesting one

`POST /api/v1/orgs/{org}/jobs` with `kind: "evidence_brief"`, `brand_id` and
`goal_id`. No `input`: the caller names a goal and nothing else.

| Situation | Answer |
| --- | --- |
| fake provider not switched on (the default) | `409 provider_not_configured`, nothing queued |
| brand not in the caller's organization | `404 brand_not_found` |
| goal not in the caller's organization, or of another brand | `404 goal_not_found` |
| goal archived | `409 goal_archived` |
| `goal_id` missing; `input` present | `422` |
| role without `job:submit` (viewer) | `403` |

The server stores in the job's input the goal **as it is at that moment**
and the name of the evidence set. A brief therefore keeps describing the
goal it was written for, even if the goal is changed or archived later.
`GET /orgs/{org}/jobs?kind=evidence_brief&brand_id=…` lists a brand's briefs.

## The contract: `evidence_brief.v1`

A separate, versioned contract; `structured_summary.v1` is unchanged.

| Field | Content | Comes from |
| --- | --- | --- |
| `synthetic` | always `true` in this slice | platform |
| `generator` | provider name (`fake`) | platform |
| `brand` | id, name, industry | the tenant's row |
| `goal` | the goal snapshot | the job's input |
| `evidence` | the evidence set: collection note, reference accounts, observations | the package |
| `analysis` | `observed` facts, `hypotheses`, `missing_evidence`, `not_claimed` | provider, validated |
| `brief` | `working_title`, `hook`, `beats`, `suggested_shots`, `cta`, `evaluation`; status `draft_for_human_review` | provider, validated |

The provider returns only `synthetic`, `analysis` and `brief`. It cannot
change the goal or the evidence. Its answer is rejected (`invalid_output`,
stored nowhere) unless:

- every observed fact cites observations that exist in the evidence;
- every hypothesis is labelled `HYPOTHESIS`, cites facts that exist, states
  a confidence and at least one reason it may be wrong;
- the brief names the hypothesis it starts from, has a hook, three to eight
  beats numbered in order, at least one shot and a three-part call to action;
- the evaluation's primary measure is **the chosen goal**: its id, its
  metric and its data source. Engagement can only appear under diagnostics.

For a goal about a business outcome (sales or leads type, an outcome
metric, or a custom metric from a source that records outcomes, which is
how [a bookings goal](goals.md) is expressed), the template counts the
outcome in the goal's own source and states that likes, comments, views and
reach are never reported as that outcome. For an attention goal it states
the opposite caution: a good result is not evidence of sales.

## Usage, errors, permissions

One usage row per attempt, exactly as for `structured_summary`: provider
`fake`, model `fake-deterministic-1`, 42 / 17 tokens (constants of the
fake), cost unknown with the reason `not_applicable_subscription`. No budget
is reserved. Errors and retries: [providers.md](providers.md).

Roles: `job:submit` (owner, admin, editor) to request; anyone who can read
jobs can read a brief. **This holds for the offline slice only**; who may
spend through a real provider is open (F2-02, F2-05).

## Migration 0013

Only the list of allowed job kinds grows. No column or row changes.
Downgrade to `0012` is refused, changing nothing, while a brief job exists.
The application databases are at `0008`; upgrading is the owner's decision
([upgrade-0011.md](upgrade-0011.md), which now ends at `0013`).

## Limits, stated plainly

- One evidence set, about an invented coffee niche, used for every brand.
- The brief's text is English template text, whatever the interface language.
- The fake never fails for a brief requested from the web page. Rejection of
  a bad provider answer is covered by tests, not by a button.
- A brief cannot be edited, approved or exported here.

## What stays open

- A real provider writing the analysis and the brief (F2-02 and its gates).
- Real evidence: collection, storage and its terms ([F3 proposal](proposals/f3-research-slice.md)).
- Whether a brief follows the brand's language; whether shots point at beats.
- Review, approval and versions of a brief by a person.
- A `bookings` metric of its own (today: a custom metric).
