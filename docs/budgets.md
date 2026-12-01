# Operational budgets and reservations — accounting semantics

Status: implemented in migrations `0005`, `0007` and `0008` (F1-05; `0007`
corrects review findings FND-R1 and FND-R2, `0008` FND-R2a and, in its
downgrade, FND-R2b), review pending. Written before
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
   organization, bound to its request (see "Operation identity"). Reserving
   again with the same key and the same request returns the existing
   reservation. The same key with a different request, operation type or
   version, amount, currency, category, provider or job is a conflict: nothing
   is reserved, sent, looked up or replayed. A retried job attempt therefore
   reuses its reservation instead of adding one.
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
   request again blindly: it asks the provider about that reservation's
   provider operation identity, and if the provider cannot answer the
   reservation becomes `reconciliation_required`.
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

## Operation identity

Two different identities exist and are never mixed.

| Identity | Chosen by | Scope | Sent to the provider |
| --- | --- | --- | --- |
| `operation_key` | the caller (for example a job step) | one organization | never |
| `provider_operation_id` | the database | one reservation, unique in the whole installation | yes: the only identity used for execution and for lookup |

**Provider operation identity.** When a reservation is inserted, a database
trigger sets `provider_operation_id` to `glr1-<reservation UUID>` and the
scheme to `reservation_v1`, whatever the caller supplied. It cannot be changed
afterwards. Two organizations that use the same `operation_key` therefore
have two reservations and two provider identities; a provider that caches
results per idempotency key cannot hand one tenant's result to the other.
Every retry and every lookup of one reservation uses the same identity,
because it is read from the reservation row, not computed by the caller.

**Request fingerprint.** `request_fingerprint` is a version prefix (currently
`v2:`) plus the SHA-256 of a canonical form of: the organization, the operation key, the operation type and
version, category, provider, amount, currency, job, and the request inputs.
Only this fingerprint is stored; the request is not. The supported input
types and their equality rules are the contract in
`glowlabs/budgets/fingerprint.py` (strings, integers, booleans, null,
`Decimal`, UUID, dates, timezone-aware datetimes, bytes, lists and dicts with
string keys; no floats, sets or arbitrary objects). A request outside the
contract is refused before anything is reserved. The fingerprint is a plain
hash, not a keyed one: it prevents correlation across tenants and keys, but
someone who can already read a tenant's rows could test guesses for a
low-entropy request. A change of the canonical form requires a new version
prefix; stored values of an earlier version are never recomputed.

A `Decimal` is compared by its exact numeric value: `1.5`, `1.50` and `15E-1`
are one value, every zero of either sign is one value, and two values that
differ in any digit are different, however many digits they have. The
canonical text is built from the number's own sign, digits and exponent
(`1.50` → `15e-1`), with no decimal arithmetic, so it does not depend on the
precision, rounding mode, exponent limits or traps of the decimal context of
the process, and it stays short for extreme exponents. The reserved amount is
rounded to six places with a fixed rule (half to even), also independent of
the caller's context.

The operation type defaults to `generic` and the version to 1. A real adapter
must pass its own type and raise the version whenever the meaning of its
request changes.

### Finding an operation at the provider (manual reconciliation)

The reservation list (`GET /orgs/{org}/budgets/{budget}/reservations`, owners
and administrators only) and the answer of a manual resolution carry what a
person needs to find the operation in the provider's own records:

| Field | Meaning |
| --- | --- |
| `provider_operation_id` | the identity the provider was given (or would have been given) for this operation |
| `provider_identity_scheme` | `reservation_v1`: unique to this reservation in the whole installation. `legacy_operation_key`: written before migration `0007`; the identity is the caller's own key, which another organization may have used too, so match date and amount as well |
| `request_fingerprint_version` | `v2`, `v1`, or `null` for a legacy reservation whose request was never recorded. `v1` and `null` mean the application cannot re-verify the request by itself |
| `dispatched_at` | when the operation was handed to the provider; `null` means it never was |
| `actual_amount` | the recorded charge; `null` means unknown or not charged, never zero |

Showing these changes nothing: no provider is called, no charge is inferred,
identities and fingerprints stay immutable, and reading writes no ledger or
audit entry. The Budgets page shows the same fields per reservation. The
caller's `operation_key` and the fingerprint value itself are not exposed.

### Reservations created before migration `0007`

They were possibly sent to a provider under the raw `operation_key`, and
their request was never recorded. Migration `0007` does not rewrite them: it
records that identity as it was (`provider_identity_scheme =
legacy_operation_key`, `provider_operation_id = operation_key`) and leaves
`request_fingerprint` empty. The application then fails closed: reusing such
a key raises `operation_key_predates_request_binding` (a kind of key
conflict) in every state. A legacy reservation is never executed, never
looked up under the old tenant-unsafe identity and never replayed. It keeps
holding capacity by the normal rules and is closed by the job-end trigger,
the expiry sweep (released if never dispatched, `reconciliation_required` if
dispatched) or manual reconciliation, where the recorded legacy identity
tells the person what to search for at the provider. No such reservation
existed in either application database when `0007` was applied (both had no
reservations at all); the policy exists for exports restored later.

### Fingerprint versions and reservations written as `v1`

| Version | Written by | Decimal values |
| --- | --- | --- |
| `v1` | migration `0007` code only (2026-11-30) | through `Decimal.normalize()`: rounded to the active context. Two different values could share a fingerprint and one value could get two (review finding FND-R2a) |
| `v2` | current | exact, context-independent (above) |

Nothing is written as `v1` any more. Migration `0008` only lets the column
hold `v2` values; it touches no row. A stored `v1` fingerprint is immutable,
is never converted to `v2` and its request is never reconstructed. The
provider identity of such a reservation does not change.

When a key is reused whose reservation holds a `v1` fingerprint:

- **The new request holds no `Decimal`.** It is compared in the `v1` form.
  For such requests `v1` was already exact, and a match proves the stored
  request held no `Decimal` either (a `Decimal` has its own marker in the
  canonical form). Match: the reservation continues as usual — same
  reservation, same `provider_operation_id`, lookup instead of resend if it
  was dispatched. No match: the ordinary `operation_key_reused` conflict.
- **The new request holds a `Decimal` anywhere.** `v1` cannot tell whether it
  is the stored request. The key is refused with
  `operation_key_fingerprint_unverifiable` (a kind of key conflict), even for
  the identical request, in every state. Nothing is executed, looked up or
  replayed through that key and nothing is written. The reservation is closed
  by the job-end trigger, the expiry sweep (released if never dispatched,
  `reconciliation_required` if dispatched) or manual reconciliation. A
  dispatched operation is therefore never sent a second time to get around
  the mismatch; work that still has to run needs a new operation key.

A fingerprint of an unknown version is refused the same way. No `v1`
reservation existed in either application database when this was written
(both had no reservations at all).

### Rolling back migration `0008`

Revision `0007` cannot hold a `v2` fingerprint. Its format check is evaluated
on every later update of a row, so at `0007` a `v2` reservation could never be
released, settled or marked for reconciliation, and a job holding one could
not finish. The downgrade from `0008` therefore has a precondition.

**Before any `v2` reservation exists** (no reservations, or only `v1` and
pre-`0007` ones): the downgrade works and leaves exactly the `0007` schema,
with the `v1`-only check fully validated. No row is changed. Upgrading again
later is safe.

```powershell
scripts\stop.ps1 -KeepDatabase
scripts\backup.ps1
services\backend\.venv\Scripts\python.exe -m glowlabs.db.migrate --downgrade 0007
```

Run the application code that matches revision `0007` afterwards.

**Once any `v2` reservation exists, in any state**: the downgrade is refused
with `downgrade to 0007 refused: N budget reservation(s) carry a version 2
request fingerprint`. Nothing is changed: the whole downgrade is one
transaction, so the revision stays `0008` and the constraint, every row,
fingerprint, provider identity and ledger entry stay as they were, and
reservations keep working. The same applies to a downgrade to any earlier
revision, which has to pass through this step.

- Closing or reconciling the reservations does **not** make the downgrade
  possible: settled and released `v2` reservations are kept as records and
  block it as well.
- The migration never deletes a reservation, rewrites a fingerprint, changes
  a provider identity, releases funds or resends an operation to make itself
  possible, and nobody should do so by hand.
- The table is locked while the precondition is checked and the constraint is
  changed, so a reservation created at the same moment either is seen (and
  the downgrade is refused) or is created against the `0007` schema
  afterwards (and refused there). If the lock cannot be taken within ten
  seconds the downgrade fails without changing anything: stop the application
  and repeat.

What to do instead: stay on `0008` and fix forward. Version `2` is the correct
form; the only reason to go back would be a fault in the newer application
code, and that is repaired in code, not by removing the schema it needs.

**Restoring a backup is a different operation, with data loss.**
`scripts\restore.ps1` restores a dump taken before the upgrade into a *new*
database; nothing does this automatically. Everything written after that
backup is absent from the restored database: jobs, results, audit and usage
records, goals, files' rows, budgets, and every reservation and ledger entry —
including reservations whose operations were already sent to a provider and
may have been charged. Those charges would no longer be tracked anywhere, the
budgets would show capacity that is not really free, and a repeated operation
would get a new provider identity and could be charged twice. Use it only for
disaster recovery, after the owner has decided so, and reconcile provider
charges for the lost period by hand.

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
