# Operational budgets and reservations — accounting semantics

Status: implemented in migration `0005` (F1-05), review pending. Written before
the code; the code follows this document. This is internal cost control for the
agency's own spending on metered services. It is **not** customer billing:
there are no plans, credits, invoices or checkout.

## What a budget is

A budget is a spending limit for one organization, one category of metered
service and one calendar month, in one currency.

| Field | Meaning |
| --- | --- |
| category | `ai_inference`, `research`, `media_processing` or `other` |
| provider | optional; empty means "any provider in this category" |
| period | a calendar month (`period_month`, always the first day) |
| currency | ISO 4217 code; amounts in another currency are rejected, never converted |
| limit | maximum for the period |

A provider-specific budget is used when one exists for the operation's
provider; otherwise the category-wide budget. With no applicable active budget
the operation is refused: no budget means no permission to spend.

Only operations that a provider charges per use need a budget. Work covered by
a fixed subscription (for example Claude Code with the official login) creates
no reservation and no charge record: a subscription is not a per-call invoice.
Local computing is not metered either. Their usage records keep saying
"unknown, with a reason" exactly as before.

## Estimates and actual charges are different things

- **Estimate**: what an operation is expected to cost, decided before it runs.
  A reservation holds an estimate.
- **Actual charge**: what the provider reported after the operation.

They are stored in different columns, shown in different columns and never
added together as if both were money spent. The only place they meet is the
capacity check, which asks "how much of the limit is still free":

```text
available = limit
          - actual charges of settled reservations
          - estimates of open reservations            (status reserved)
          - estimates of unresolved reservations      (status reconciliation_required)
```

Released reservations hold nothing. An unknown charge is never treated as zero:
an unresolved reservation keeps holding its full estimate until a person
resolves it.

## Reservation states

```text
reserved ──settle(actual)──────────────► settled      (actual charge known)
   │  └──release(no charge possible)───► released     (nothing was charged)
   └──outcome unknown──► reconciliation_required ──resolve──► settled | released
```

| State | Meaning | Holds capacity |
| --- | --- | --- |
| `reserved` | capacity is held for an operation that has not finished | estimate |
| `settled` | finished; the actual charge is recorded | actual charge |
| `released` | finished or never ran; nothing was charged | nothing |
| `reconciliation_required` | a charge may exist and its amount is unknown | estimate |

`settled` and `released` are final. The database rejects any later change to a
final reservation and any change to the reserved amount.

### The dispatch marker

Just before the request leaves for the provider, the reservation is marked
`dispatched` in its own committed transaction. That marker is what makes
recovery safe:

- **not dispatched**: no charge can exist, so the reservation may be released;
- **dispatched and outcome unknown**: a charge may exist, so it must not be
  released. It becomes `reconciliation_required`.

## Rules

1. **Reserve before running.** Reserving is atomic per budget: concurrent
   requests are serialized and a request that would exceed `available` is
   rejected. Nothing is dispatched without a reservation.
2. **Idempotency.** Each operation has an `operation_key`, unique per
   organization. Reserving again with the same key returns the existing
   reservation (a different amount or budget with the same key is a conflict).
   A retried job attempt therefore reuses its reservation instead of adding one.
3. **Settle or release exactly once.** Repeating the same settlement or release
   changes nothing and writes nothing. Settling with a different amount is a
   conflict. Every transition writes one ledger entry; the ledger has a unique
   key per reservation and transition.
4. **An actual charge may exceed its estimate.** It is recorded as reported.
   `available` can then be negative and further reservations are refused; the
   view shows the budget as over its limit.
5. **Cancellation and job end.** When a job reaches a final state (succeeded,
   failed, cancelled, dead-letter), by any path, each reservation it still
   holds open is closed by a database trigger: released if it was never
   dispatched, `reconciliation_required` if it was.
6. **Worker death.** An expired lease does not touch reservations. If the job
   is retried, the next attempt finds the reservation by its key. If the
   earlier attempt had already dispatched, the next attempt does not send the
   request again blindly: it asks the provider about that operation key, and if
   the provider cannot answer the reservation becomes
   `reconciliation_required`.
7. **Expiry.** A reservation has an expiry time. An open reservation past it
   whose job is no longer running is closed by the same rule as in 5. The
   worker runs this sweep periodically.
8. **Reconciliation is a human decision.** An owner or admin resolves an
   unresolved reservation by recording the actual charge (possibly zero, as a
   stated fact) or by confirming that nothing was charged, with a note.
9. **Tenant isolation.** Budgets, reservations and ledger entries carry the
   organization and are protected by row level security and composite foreign
   keys, like every other tenant table.
10. **Audit.** Every change is in the append-only budget ledger and in the
    audit log.

## Provisional business policies (owner decision pending)

These were chosen so the mechanism could be built and tested; they are easy to
change and are not approved policy:

- periods are calendar months;
- the category list above;
- default reservation lifetime of 24 hours;
- only owners and admins can see budgets and resolve reservations;
- lowering a limit below what is already committed is allowed and simply stops
  new reservations;
- no automatic carry-over between months and no currency conversion.

## Not built

Pricing plans, customer subscriptions, credits, checkout, invoices, rate cards,
allocation of shared costs across clients, and any real provider adapter. The
lifecycle is validated with a deterministic fake adapter in the test suite; no
external service is called.
