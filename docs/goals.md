# Brand goals: units, baseline and target, bookings

## Units follow the metric

The goal form offers only the units the server accepts for the chosen
metric. The rules live in one place, `glowlabs/domain/goals.py`; the web
application reads them from `GET /api/v1/goal-rules` and does not keep its
own copy. The server still validates every goal, whatever the form offered.

| Metric | Units offered |
| --- | --- |
| Reach, Impressions, Followers, Video views, Profile visits, Link clicks, Leads, Conversions | Number |
| Engagement rate | Percent, Ratio |
| Revenue | Money |
| Custom metric | Number, Percent, Money, Ratio |

When the metric changes, in the create form or while editing, a unit that
is no longer allowed is replaced by the first allowed one, and the currency
is removed from the form and from what is sent as soon as the unit is not
Money. A stored unit that is still valid is kept; a stored unit that no
longer fits is corrected when the goal is opened for editing.

While the rules are loading, and if they cannot be loaded, the form offers
no unit, says why, and cannot be sent ("Try again" reloads the rules). It
never guesses. The server validates in any case.

Reported case (owner walkthrough, 2026-12-02): **Reach with Money and a
currency field.** Cause: only Engagement rate and Revenue had a unit rule,
so Reach accepted any unit, on the server too; and going from Revenue to
Reach kept Money. Since session 2026-12-02-03 metrics that count things
accept Number only (decision in ADR-027), the server refuses anything else
(`unit_not_valid_for_metric`), and the form behaves as described above.

A goal saved earlier with a count metric and another unit keeps its stored
values. It can be archived as it is; changing it requires choosing a valid
unit (the edit form does that on opening). No database constraint was added
for the new rule: existing rows could violate it.

Reported case (owner walkthrough, 2026-12-01): Engagement rate with Number
was accepted by the form and rejected on submit. It can no longer be
selected; sent directly to the API it is still refused
(`unit_not_valid_for_metric`).

## Baseline and target

- **Baseline**: where the number is today. Example: 1,200 followers now, or
  a 2.5% engagement rate. If it has not been measured, leave it empty and
  choose the reason.
- **Target**: where it should be by the due date. Example: 1,500 followers,
  or a 4% engagement rate.

Both texts are shown under the fields, in English and Spanish.

## A bookings (reservations) goal

**It can be expressed today**, as a custom metric:

| Field | Value |
| --- | --- |
| Goal type | Sales (or Leads) |
| Metric | Custom |
| Metric label | for example "Bookings per month" |
| Data source | CRM, E-commerce, Web analytics, Manual or Other |
| Unit | Number |
| Baseline / target | for example 12 → 20 |

Instagram Insights is not a valid source for it in practice: it cannot see
a booking. Engagement metrics (profile visits, link clicks, messages, likes)
must never stand in for bookings; the existing rule that sales and leads
goals need an outcome metric is what keeps them apart.

**The gap.** There is no `bookings` metric, so each bookings goal is a
free-text label: two brands can spell it differently, and reports cannot
group or compare them. There is also no data source that means "the booking
system"; the closest are CRM, E-commerce, Manual and Other.

**Smallest contract change (proposal, not implemented):**

1. Add `bookings` to the metrics, as an outcome metric: allowed for Sales
   and Leads goals, refused with Instagram Insights as the source, unit
   Number. One migration (the metric check), one line in each rule set, one
   label per language.
2. Optionally, a data source `booking_system`. Without it, CRM or Manual
   remain usable.

**The source needed to count bookings**: the place where bookings are
actually recorded. In order of reliability: the booking or reservation
system's own count (or its export); the CRM; a booking-confirmation event in
web analytics; a hand count from a booking sheet (source Manual). Until one
of these is connected or entered, the current value of a bookings goal is
unknown, and it is shown as unknown.
