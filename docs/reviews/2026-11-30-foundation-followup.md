# Foundation follow-up — one correction remains

Reviewed commit: `64f1cff`, following `740a817` on the existing work branch.
Scope: FND-R1/R2/R3 corrections, migration 0007, budget fingerprint and proxy.

## Accepted corrections

- FND-R1: database-assigned immutable reservation identity is used for execute
  and lookup. Legacy reservations fail closed without provider interaction.
- FND-R3: body limits are selected by endpoint and counted while reading.
  The original JSON upload bypass probe now returns 413 without buffering.
- Both original Python probes pass unchanged. The original ordinary-input
  FND-R2 reproduction is fixed, but the new decimal input contract has the
  remaining defect below. FND-R2 is not fully accepted yet.

## FND-R2a — P2: decimal canonicalization rounds and depends on ambient context

Location: `services/backend/src/glowlabs/budgets/fingerprint.py:60`.
`Decimal.normalize()` applies the current decimal context before removing
trailing zeros. It is not an exact, context-independent normalization.

With default precision, these distinct supported request values:

```text
1.12345678901234567890123456781
1.12345678901234567890123456782
```

both canonicalize to `1.123456789012345678901234568`. Reproduced through
`run_metered` against PostgreSQL: changing the request from the first value
to the second silently replays the original operation instead of raising
`OperationKeyConflict`.

Also, `Decimal('1.234567')` canonicalizes differently at precision 6 versus
the default precision. Identical requests can therefore conflict when
retried under a different decimal context. This affects request values,
not only the six-decimal monetary reservation field.

Acceptance:

- Canonicalize supported finite Decimal values exactly, independently of
  context precision, rounding, exponent limits and traps. Tuple-based
  normalization can avoid arithmetic rounding.
- Preserve equality of numerically equal decimals with different trailing
  zeros; preserve signed-zero policy; distinguish unequal values.
- Add normal-suite regression coverage for high precision and varying
  decimal contexts, including the end-to-end operation-key conflict.
- Respect the documented fingerprint version policy. Do not silently
  reinterpret persisted v1 hashes or reconstruct requests from hashes.
  Document a safe compatibility policy if a new fingerprint version is used.

## Reproduction

From repository root, with the selected database engine running:

```powershell
. ./scripts/_common.ps1
Import-GlowEnv | Out-Null
& $VenvPython -m pytest docs/reviews/decimal_fingerprint_probes.py -q
```

Result: **3 failed**, all for the one defect above. Uses the restricted app
role and disposable `glowlabs_review_20261130`; no external provider calls.
The existing original review probes remain unchanged.

## Boundaries

Independent portable PostgreSQL validation: **272 backend passed**, typecheck
passed, **14 web unit tests passed**, original Python probes **2 passed**,
original proxy probe **exit 0 / 413**. One existing Starlette/httpx warning.
New decimal probes: **3 failed**, exposing FND-R2a. Remote development branch
tip verified at `64f1cff`. The review database was removed and portable
PostgreSQL stopped after validation. Review documents/probes are uncommitted.

No production fixes, application migrations, commit, push or merge were
performed in this review. Application data and `.env` were unchanged.
Compose, browser suites, real Safari, large-file memory measurements and
real-provider integration were not rerun. VS-01 remains incomplete.
