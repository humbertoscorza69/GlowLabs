# Windows demo review of 0a1a94b

Independent run on portable PostgreSQL with the process-only loopback port
65432: `scripts/demo.ps1 -Engine portable -NoBuild` passed all 13 steps.
The isolated stack stopped afterwards. Application data and .env were untouched.
Compose and upgrade-rehearsal results remain implementer evidence for this review.

The scripted portable demo is verified. One runbook correction remains for
Compose with `-KeepRunning`: the demo restores the caller's overrides when it
returns. When `.env` selects portable, a bare stop command therefore targets
portable PostgreSQL instead of the Compose database left by the demo.
Document an explicit matching engine override when stopping, and make the
script's printed guidance match the runbook.

F2-01 remains a proposal. VS-01 remains open. See DECISIONS.md and BACKLOG.md
for the separate Apify and Meta product direction.
