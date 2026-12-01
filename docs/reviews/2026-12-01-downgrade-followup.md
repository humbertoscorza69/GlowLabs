# FND-R2b follow-up review

Reviewed commit: `b2cd3dc`, changes after `903872d` on
`work/foundation-completion-2026-11-28`. Remote tip verified independently.

## Findings

**FND-R2b accepted.** Independent validation on portable PostgreSQL:

- `scripts/test.ps1`: **309 backend passed**, typecheck passed,
  **14 web unit tests passed**.
- Downgrade probe: **1 passed**; decimal probes: **3 passed**;
  foundation probes: **2 passed** (each file run separately).
- Proxy probe: **exit 0**, status 413 without buffering.
- One existing third-party Starlette/httpx deprecation warning.

Review database removed after testing; portable PostgreSQL stopped.
`.env` unchanged. Review artifacts and status updates are uncommitted.

No new actionable findings in the correction scope. The downgrade acquires
ACCESS EXCLUSIVE before inspecting reservations, retaining the lock through
the constraint change and transaction commit. It refuses incompatible rows
in every state, including final rows, before changing the constraint.
Compatible data receives the fully validated 0007 check. The upgrade SQL is
unchanged. Alembic wraps the downgrade path in a transaction; refusal rolls
back the revision and schema changes. The explicit CLI downgrade entry point
does not change the default upgrade behavior.

The adapted review probe verifies refusal, unchanged revision/constraints/
rows/ledger, subsequent reservation release, preserved provider identity,
and continued refusal after release. Earlier probes remain unchanged and
pass. The normal regression suite covers concurrent inserts before and
during the downgrade, lock timeout, all reservation states, job finalization
after refusal, compatible downgrade/re-upgrade, and the CLI entry point.

## Scope and remaining work

This is acceptance of the corrective implementation, not completion of VS-01
or approval of all product-policy ADRs. FND-R1, FND-R2 (including R2a/R2b),
and FND-R3 have no remaining requested corrections from this review sequence.

Application databases were not queried, migrated, downgraded or restored.
Their last reported revision is 0007; the planned backup and migration to
0008 remain an operational next step before using the current reservation
code. No application migration was authorized or performed by this review.

Compose/browser/Safari suites were not rerun by Codex in this session.
The implementer's two-engine results remain separate evidence. No real
provider calls, public access, commit, push or merge were performed.
Safari, remaining foundation gaps/policies, and the missing GitHub base
branch remain open as documented in the backlog.
