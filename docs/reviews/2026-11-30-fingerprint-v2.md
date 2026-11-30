# Fingerprint v2 review — decimal correction accepted, rollback correction needed

Reviewed commit: `903872d`, correction scope after `64f1cff`.

## FND-R2a accepted

The digit/exponent representation preserves exact Decimal values without
ambient arithmetic. Trailing zeros and signed zero have explicit consistent
semantics; extreme exponents stay compact. New fingerprints are versioned v2.
Stored v1 comparisons reject Decimal requests and preserve provider identities.
The three original decimal probes pass unchanged, as do the two foundation
probes and the proxy limit probe (413).

## FND-R2b — P2: downgrade strands existing open v2 reservations

Location: `services/backend/migrations/versions/0008_fingerprint_v2.py`,
`DOWNGRADE` constraint `reservation_fingerprint_format`.

The downgrade installs a v1-only CHECK constraint with NOT VALID. PostgreSQL
skips validating existing rows when installing that constraint, but still
enforces it on subsequent UPDATEs, including changes to other columns.

Reproduction on a disposable database:

1. At revision 0008, create a v2 reservation, still reserved and undispatched.
2. Downgrade to 0007: command succeeds and the row remains.
3. Release the reservation: UPDATE fails with CheckViolation on
   `reservation_fingerprint_format`, although the fingerprint is unchanged.

Consequences: pending v2 reservations cannot be released, settled, or marked
uncertain after the advertised rollback. The job-end trigger uses the same
table updates, so affected job finalization can also roll back. The existing
migration test checks row survival and INSERTs, but misses this lifecycle.

Acceptance: define a safe downgrade policy. Either refuse downgrade atomically
when incompatible rows exist, with actionable guidance, or implement and test
compatibility that preserves closure/reconciliation without reinterpreting
fingerprints or changing provider identities. Do not silently leave an
apparently successful but unusable rollback. Update the documented rollback
procedure and cover reserved, dispatched and reconciliation-required rows.
No application rollback or migration is authorized by this review.

## Reproduction command

```powershell
. ./scripts/_common.ps1
Import-GlowEnv | Out-Null
& $VenvPython -m pytest docs/reviews/fingerprint_downgrade_probe.py -q --tb=short
```

Result: **1 failed**, CheckViolation on release after downgrade. The probe uses
`glowlabs_review_20261130` only and restores its schema to head in finally.
If the fix chooses safe refusal, adapt this new probe to assert atomic refusal
and unchanged schema/data rather than successful downgrade. Earlier decimal,
foundation and proxy probes should remain unchanged.

## Scope and operational state

Independent validation on portable PostgreSQL: **296 backend passed**,
typecheck passed, **14 web unit tests passed**, decimal probes **3 passed**,
foundation probes **2 passed**, proxy probe **exit 0**. One existing
Starlette/httpx deprecation warning. New downgrade probe: **1 failed**.
Remote work-branch tip independently verified at `903872d`. The disposable
review database was removed and portable PostgreSQL stopped after testing.

No production code, application data, application schema or `.env` modified.
No real provider calls, commit, push or merge. Review changes are uncommitted.
Application databases still require the planned backup and upgrade before v2
reservations can be used; this review did not perform that upgrade.
Compose/browser/Safari suites and real-provider integration were not rerun.
VS-01 remains incomplete.
