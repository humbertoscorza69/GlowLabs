# Foundation review — changes requested

Reviewed commit: `740a817`, branch `work/foundation-completion-2026-11-28`.
This review focuses on budget execution, asset boundaries, restore safeguards,
and the web proxy. No production code, application data, credentials, remote
branches, or environment settings were changed. No real provider was invoked.

## FND-R1 — P1: provider idempotency keys collide across tenants

`services/backend/src/glowlabs/budgets/metered.py:121,129` forwards the caller's
raw operation key to both lookup and execute. Reservations scope that key by
organization, but the adapter has no tenant argument or enforced namespace.
Two organizations can legitimately use `research-1` with a shared adapter.
An idempotent provider then returns the first organization's result to the
second, while both organizations record a settlement.

Reproduced with a protocol-compliant simulated provider that caches results by
key: organization B received `{"private": "tenant-a"}` instead of its own
payload. No external data was sent. RLS cannot protect the provider cache.

Acceptance: persist/use a collision-resistant provider operation identity
(for example the reservation UUID) consistently for execution and lookup.
Two tenants using the same caller key must obtain separate results; retries
of one reservation must retain the same provider identity. Account for any
already-dispatched reservations when changing the identity scheme.

## FND-R2 — P2: operation identity does not bind the request

`services/backend/src/glowlabs/budgets/service.py:214` hashes financial fields
and job ID, but not the actual request passed to `run_metered`. Reusing a key
with a different query and identical financial fields returns a successful
replay of the old reservation; the new operation is silently skipped.

Reproduced by calling the same tenant/key first with query `original` and
then `different`: the expected `OperationKeyConflict` is not raised.

Acceptance: define a stable request fingerprint (including relevant operation
type/version), persist it, and reject changed semantic inputs before provider
execution or replay. Identical canonical inputs must remain idempotent.
Do not persist sensitive raw requests merely to implement this check.

## FND-R3 — P2: JSON content type bypasses proxy upload limits

`apps/web/src/app/api/[...path]/route.ts:99-103` limits only the streamed
branch. Client-controlled JSON content type, or a missing content type,
selects `forwardBuffered`, which calls `request.arrayBuffer()` at line 52
without a byte limit, before upstream authentication or upload validation.
A large body can therefore consume web-server memory despite the asset limit.

Reproduced by executing the actual transpiled route with a mocked upstream,
a 16-byte configured limit, and a 32-byte JSON upload. Result: status 200,
`buffered: true`, rather than 413. No network or large allocations were used.

Acceptance: enforce body limits regardless of declared media type, including
absent/false Content-Length. Asset uploads should stream by endpoint semantics;
buffered JSON endpoints also need a bounded reader. Test early rejection,
chunked bodies, JSON uploads, and preservation of upstream auth/error behavior.

## Reproduction

From repository root with the selected PostgreSQL engine running:

```powershell
. ./scripts/_common.ps1
Import-GlowEnv | Out-Null
& $VenvPython -m pytest docs/reviews/foundation_probes.py -q
node docs/reviews/proxy_limit_probe.cjs
```

The Python probes provision only `glowlabs_review_20261130` and use the normal
restricted application role. Current result: **2 failed** (expected regression
failures). The proxy probe exits 1 for FND-R3. These probes are intentionally
outside normal test discovery and must become green after correction.

## Integration status

Independent baseline validation on portable PostgreSQL: **233 backend passed**,
TypeScript check passed, **4 web unit tests passed**. One existing third-party
Starlette/httpx deprecation warning. Browser and Compose suites were not rerun.
The review database was removed and portable PostgreSQL stopped after testing;
the application database and `.env` were unchanged. Review artifacts and status
documentation remain uncommitted for the next agent.

Remote HEAD was independently verified at `740a817` on the work branch.
No merge or push performed. The remote base-branch question remains as
documented in the implementation handoff. Real Safari, second-host restore,
large-upload memory measurement, and real provider behavior were not tested.
VS-01 remains incomplete. Correct these findings before approval.
