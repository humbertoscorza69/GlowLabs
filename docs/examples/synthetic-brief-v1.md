# Synthetic example: from Reel observations to a brief

> **Everything on this page is synthetic.** It is a hand-written example of
> the *format* a future research slice (F3) should produce, so the owner and
> the partner can say whether it would be useful. No account, Reel, number or
> trend here is real. Nothing was collected from Instagram. No AI wrote it,
> and the fake provider did not generate it. **It is not a trend report.**

Machine-readable version: [synthetic-brief-v1.json](synthetic-brief-v1.json)
(`evidence_brief_fixture.v1`), checked by
`tests/backend/test_synthetic_brief_fixture.py`.

## What was used

**Brand:** Café Lumen, specialty coffee (the synthetic demo brand).

**Goal:** Saturday tasting bookings, from 12 to 20 per month between
2027-01-01 and 2027-03-31. Counted by hand from the café's booking sheet.
Instagram engagement is never counted as a booking.

**Reference observations (mock):** six Reels from three made-up reference
accounts, one collection on 2026-12-01.

| Reel | Account | Opening | Length | Views | Likes | Comments | Views vs the account's own median |
| --- | --- | --- | --- | --- | --- | --- | --- |
| obs-1 | A (median 10,000) | process close-up | 24 s | 21,000 | 1,300 | 42 | **2.1×** |
| obs-2 | A | talking to camera | 41 s | 7,000 | 310 | 9 | 0.7× |
| obs-6 | A | process close-up | 22 s | 16,000 | 980 | 27 | **1.6×** |
| obs-3 | B (median 4,000) | process close-up | 19 s | 7,200 | 520 | 31 | **1.8×** |
| obs-4 | B | talking to camera | 37 s | 3,600 | unknown: hidden by the account | 12 | 0.9× |
| obs-5 | C (only 2 Reels sampled) | montage, popular audio | 15 s | 52,000 | 2,900 | 64 | unknown: sample too small |

Saves and shares: unknown for every Reel (not available from the source).
Not shown as zero.

Raw popularity and relative performance are different things: obs-5 has by
far the most views and is the one Reel that cannot be ranked.

## What was observed

1. The three Reels that open with a process close-up have 1.6, 1.8 and 2.1
   times their own account's median views (obs-1, obs-3, obs-6).
2. The two that open with a person talking to camera have 0.7 and 0.9 times
   (obs-2, obs-4).
3. The most viewed Reel (obs-5) cannot be compared with its account's usual
   performance.
4. The close-up Reels are shorter (19 to 24 s) than the talking ones (37 and
   41 s).

## What might explain it

**HYPOTHESIS 1 (low confidence).** In this niche, opening on the coffee
being made, not on a person talking, may hold attention better in the first
seconds. *Why it may be wrong:* five Reels from two accounts; length differs
between the groups, so opening and length cannot be told apart; posting
time, audio and topic were not controlled.

**HYPOTHESIS 2 (low confidence).** Reels under 25 seconds may be watched to
the end more often. *Why it may be wrong:* there is no retention data; this
is inferred from views only.

## What is missing

- Retention: "holds attention" is not measured anywhere in this evidence.
- Saves and shares.
- A second collection: without it, growth and freshness cannot be computed,
  so nothing here can be called a trend.
- Any link between these Reels and bookings. Views of other accounts say
  nothing about Café Lumen's bookings.
- Café Lumen's own Reels: there is no own baseline.

**Not claimed:** that a process close-up causes more views; that more views
lead to more bookings; that any of these Reels is a current trend.

## The brief (draft for human review), from hypothesis 1

**Working title:** The Saturday tasting, from the first pour.

**Hook (0–2 s):** close-up, hot water hits the coffee bed, bloom rising. No
speech. Text on screen: "Three coffees. One Saturday morning."

**Beats:**

1. 0–2 s. The first pour, close up.
2. 2–8 s. Three cups lined up on the tasting table; a hand turns each label
   to camera.
3. 8–15 s. Two guests tasting; one short natural reaction, no scripted line.
4. 15–20 s. The barista says one sentence to camera: what you learn in 45
   minutes.
5. 20–23 s. Call to action, on screen and spoken.

**Suggested shots:** macro of the bloom (window light, 50 fps); top-down of
the three cups and tasting cards; over-the-shoulder of a guest smelling the
cup; medium shot of the barista for the single spoken line; static shot of
the booking card for the end frame.

**CTA:** "Saturday tastings are open. Book your seat with the link in our
profile." On screen: "Book a Saturday tasting: link in profile".

**How to evaluate it:**

- *Primary (the goal):* count bookings on the booking sheet in the 14 days
  after posting and compare with the 14 days before; ask each guest how they
  heard about the tasting. Success: at least 4 more bookings, with at least
  2 guests naming Instagram.
- *Diagnostics only:* views relative to Café Lumen's own median (once 5 own
  Reels are measured); link clicks from the profile.
- Likes, comments and views are never reported as bookings.
- One Reel does not prove hypothesis 1. If the result is good, repeat with a
  talking-to-camera opening on the same topic to compare.

## What feedback would help

- Is this the level of detail you would hand to whoever films?
- Is the split between "observed", "hypothesis" and "missing" clear, and is
  anything stated too strongly?
- Is the evaluation realistic for a small business (a hand count, 14 days)?
- What is missing for you to approve or reject a brief like this?

## Why this is a fixture and not a job output

The implemented job kind `structured_summary` returns `{title, points,
synthetic}`: one title and up to five short lines. A brief does not fit that
shape, and stretching it would silently change what the job means. So the
brief is a versioned fixture, and the smallest follow-on contract is
proposed instead:

- a **new job kind** `evidence_brief` with its own output schema
  `evidence_brief.v1` (the `analysis` and `brief` parts of the fixture:
  observed facts with references, labelled hypotheses, missing evidence,
  hook, ordered beats, shots, CTA, evaluation tied to a brand goal);
- **input**: a brand goal id and a list of observation ids of that brand
  (observations are an F3 table; see
  [the F3 proposal](../proposals/f3-research-slice.md));
- the same provider interface, usage ledger, retry rules and tenant scope
  as `structured_summary`; the fake would return this fixture's shape;
- a review state on the result (draft, needs changes, approved, rejected),
  which is part of the F3 proposal;
- `structured_summary` stays exactly as it is.

This is a proposal. Nothing of it is implemented.
