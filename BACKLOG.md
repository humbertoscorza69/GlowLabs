# Backlog ejecutable

## Reproducible upgrade, VS-01 demo, F2-01 proposal — 2026-12-01 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-12-01-04.md](docs/sessions/2026-12-01-04.md).
Base `1b32c84` (ACC-R1, ACC-R2 accepted by Codex). New work here is
implemented and tested by the implementer, **not independently accepted**.
VS-01 is **not complete**.

| ID | Status | Done in this session | Still missing |
| --- | --- | --- | --- |
| ACC-R1, ACC-R2 | ACCEPTED (Codex, `1b32c84`) | Compose validation that was pending: done, green | — |
| F1-01 | REVIEW | Scripts use one effective database port (`doctor.ps1` schema check, `db.ps1` status/start); clear message when Windows has reserved a port; `scripts\demo.ps1` | Clean-machine install |
| F1-02 | REVIEW | `0008` to `0011` rehearsed on disposable data on both engines with backup, restore and functional checks; owner runbook [docs/upgrade-0011.md](docs/upgrade-0011.md) | The upgrade of the application databases themselves: owner's decision |
| F1-07 | BLOCKED (partial) | Scripted VS-01 demo (13 steps) green on both engines; runbook [docs/demo-vs01.md](docs/demo-vs01.md); full suites and browser suites green on both engines | Real Safari; clean machine; reboot; owner decisions (ADR-010, -014, -015, -023); Codex review |
| F2-01 | TODO, proposal ready | Contract, fixtures and 13 acceptance cases as a proposal: [docs/proposals/f2-01-ai-provider.md](docs/proposals/f2-01-ai-provider.md) (ADR-025). **No code**: its dependencies F1-07 and F0-08 are not met | Decision whether the offline part may start before VS-01 closes; then implementation |

Suites on portable PostgreSQL and on Docker Compose (database on loopback
port 65432 by process override; Windows reserves 55432 on this PC): backend
368 passed, web typecheck + 14 unit tests, Edge + Chrome 56 passed, all
review probes pass. Schema head `0011`; application databases untouched at
`0008`.

## Codex follow-up — 2026-12-01

ACC-R1/R2 accepted at `1b32c84`. Reviewed the session issuance lock and
privilege change, and the authorization check for invitation replacement.
Independent portable run: 12 targeted tests and 2 original probes passed.
Compose remains pending. VS-01 remains open.

## Account corrections — 2026-12-01 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-12-01-03.md](docs/sessions/2026-12-01-03.md).
"FIXED" = corrected and tested by the implementer; **not** independently
accepted. VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| ACC-R1 | F1-03 | FIXED, review pending | Sessions are issued only by `auth_issue_session` (migration `0011`): it locks the user's row and requires the stored hash to be the one just verified, so a login and a password change are serialized in both orders; the runtime role lost `INSERT` on `sessions` |
| ACC-R2 | F1-03 | FIXED, review pending | `invitation_create` applies the withdrawal rule to every open invitation it would replace, before writing, under the organization lock; replacements are audited |

Portable PostgreSQL: backend 368 passed, typecheck, 14 web unit tests, Edge +
Chrome 56 passed; Codex's account probes pass unchanged, earlier probes pass.
**Docker Compose: NOT RUN** (Docker Desktop failed to start on this PC).
Schema head `0011`; application databases untouched at `0008`.

## Codex review — 2026-12-01

F1-03 requires corrections **ACC-R1 (P1)** and **ACC-R2 (P2)** before
acceptance. See [account review](docs/reviews/2026-12-01-accounts.md).
The portable run passed 356 backend and 14 web unit tests plus typecheck.
The two new account probes failed. VS-01 remains open.

## Foundation slices — 2026-12-01 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-12-01-02.md](docs/sessions/2026-12-01-02.md).
Base `b2cd3dc` (accepted). "REVIEW" = implemented and tested by the
implementer on Windows, **not independently accepted**. VS-01 is **not
complete**. This table supersedes the statuses of the same IDs further down.

| ID | Status | Done in this session | Still missing |
| --- | --- | --- | --- |
| F1-01 | REVIEW | Schema compatibility check at start (API, worker, `start.ps1`, `doctor.ps1`), migration `0009`, ADR-022; second checkout on this PC installed and run from a path with spaces; clear refusal for a non-ASCII path | Install on a clean machine; full stack from a non-ASCII path is not possible with portable PostgreSQL |
| F1-02 | REVIEW | Migrations `0009`, `0010`; upgrade from `0009` with data and from empty; downgrade of `0010` refused once account records exist. Application databases backed up (restore verified) and upgraded `0007` to `0008` | `0009` and `0010` on the application databases: needs the owner's go-ahead (backup, then `scripts\migrate.ps1`) |
| F1-03 | REVIEW | Members (list, role, revoke, restore), invitations (single use, expiring, by hand), self-service password change; API, database rules, web (EN/ES), 36 backend tests, 9 browser journeys per browser; ADR-023 | Owner decision on the proposed policies (ADR-023); password recovery, e-mail and administrator reset are deliberately not built |
| F1-05 | REVIEW (partial) | Reconciliation shows the provider operation identity, scheme and fingerprint version (API and Budgets page), ADR-024 | As before: no real metered provider; rate cards, allocation, invoices are F2-05; provisional policies (ADR-014) |
| F1-06 | REVIEW | Export, verify and restore re-run on disposable data on both engines with the new tables; restart persistence on both engines | Retention/deletion policy (F0-06); storage quota; restore on a second machine |
| F1-07 | BLOCKED (partial) | Edge and Chrome: 56 browser tests on portable and on Compose | Real Safari; clean machine; reboot; Codex review; owner decisions |

Suites, portable PostgreSQL and Docker Compose alike: backend 356 passed, web
typecheck + 14 unit tests, Edge + Chrome 56 passed; all review probes pass.
Schema head `0010`; application databases at `0008`.

## Codex follow-up — 2026-12-01: FND-R2b ACCEPTED

Correction review of `b2cd3dc`: no new actionable findings. FND-R2b is accepted,
closing the remaining requested correction in FND-R2. FND-R1, FND-R2a and
FND-R3 remain accepted. Evidence:
[review](docs/reviews/2026-12-01-downgrade-followup.md).
Independent portable run: 309 backend, typecheck, 14 web unit tests and all
review probes pass. This supersedes review-pending statuses below.
VS-01 is not complete. Application backup/migration to 0008 remains pending;
no application database was modified during this review.

## FND-R2b correction — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-03.md](docs/sessions/2026-11-30-03.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. FND-R1, FND-R3 and FND-R2a are accepted by Codex.
VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R2b | FND-R2 / F1-05 | FIXED, review pending | Downgrade of `0008` locks the table and refuses atomically while any version 2 reservation exists (any state); with compatible data it restores the validated `0007` check; explicit `--downgrade` in the migration runner; rollback procedure documented (ADR-021) |

Suites after the correction, portable PostgreSQL and Docker Compose alike:
backend 309 passed, web typecheck + 14 unit tests; the adapted downgrade
probe and all earlier probes pass. Browser suites not rerun (migration-only
change). Application databases untouched, still at `0007`.

## Codex review — 2026-11-30 fingerprint v2 (historical)

FND-R2a accepted at `903872d`; exact Decimal and previous review probes pass.
**FND-R2b — P2 at review**, parent F1-05: make downgrade from 0008 safe in the
presence of v2 reservations (atomic refusal or tested lifecycle compatibility).
One migration owner; acceptance criteria and reproduction in
[the v2 review](docs/reviews/2026-11-30-fingerprint-v2.md).
This supersedes earlier FND-R2a review-pending status; VS-01 stays incomplete.

## FND-R2a correction — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-02.md](docs/sessions/2026-11-30-02.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. FND-R1 and FND-R3 were accepted by Codex. VS-01 is not
complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R2a | FND-R2 / F1-05 | FIXED, review pending | Decimal values canonicalized from sign, digits and exponent (no arithmetic, no decimal context); fingerprint version `v2`; migration `0008` widens the format check only; stored `v1` fingerprints verified in their own form when the request holds no Decimal, refused otherwise (ADR-020) |

Suites after the correction, portable PostgreSQL and Docker Compose alike:
backend 296 passed, web typecheck + 14 unit tests; all Codex probes pass
unchanged. Browser suites not rerun (no browser, API-contract or proxy
change). Schema head `0008`; the application databases are still at `0007`
and need `scripts\backup.ps1` then `scripts\migrate.ps1` before the
application is started with this code.

## Codex follow-up — 2026-11-30 (historical)

Review of `64f1cff`: FND-R1 and FND-R3 accepted within correction scope;
FND-R2 requires **FND-R2a (P2 at review)**, exact context-independent Decimal
fingerprinting with a documented persisted-version compatibility policy.
Dependency: budget fingerprint contract (one implementation owner).
Acceptance criteria and reproducible probes:
[follow-up review](docs/reviews/2026-11-30-foundation-followup.md).
VS-01 remains incomplete. This block supersedes earlier review-pending states.

## Review corrections — 2026-11-30 (Claude Code): FIXED, awaiting Codex review

Evidence: [docs/sessions/2026-11-30-01.md](docs/sessions/2026-11-30-01.md).
"FIXED" = corrected and tested by the implementer on Windows; **not**
independently accepted. Codex's probes pass unchanged. VS-01 is not complete.

| ID | Parent | Status | Correction |
| --- | --- | --- | --- |
| FND-R1 | F1-05 | FIXED, review pending | Provider sees only `provider_operation_id` (`glr1-<reservation UUID>`, assigned by the database, immutable) for execute and lookup; migration `0007`; legacy reservations fail closed (ADR-018) |
| FND-R2 | F1-05 | FIXED, review pending | Versioned canonical request fingerprint stored per reservation; changed request, operation type or version conflicts before anything is sent or replayed (ADR-018) |
| FND-R3 | F1-06 | FIXED, review pending | Proxy limits every body by endpoint, counts received bytes, ignores Content-Type, validates Content-Length, times out, cleans up on disconnect (ADR-019) |

Suites after the corrections, portable PostgreSQL and Docker Compose alike:
backend 272 passed, web typecheck + 14 unit tests, Edge + Chrome 38 passed.
Schema head `0007`; both application databases backed up and upgraded.

## Codex review — 2026-11-30: changes requested (historical)

Review: [findings, acceptance criteria and probes](docs/reviews/2026-11-30-foundation.md).
Superseded by the block above; kept as the record of what was requested.

| ID | Parent | Status at review | Required correction |
| --- | --- | --- | --- |
| FND-R1 | F1-05 | P1 | Tenant-safe provider operation identity for execute and lookup; preserve retry identity |
| FND-R2 | F1-05 | P2 | Bind reservation idempotency to a canonical semantic request fingerprint |
| FND-R3 | F1-06 | P2 | Enforce proxy body limits independent of Content-Type and Content-Length |

Dependencies: FND-R1/R2 share the budget contract and should have one owner;
FND-R3 can be corrected independently. Acceptance: review probes green plus
targeted regression tests and the existing suites. No external paid calls needed.

## Foundation completion — 2026-11-28 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-11-28-01.md](docs/sessions/2026-11-28-01.md).
Committed on branch `work/foundation-completion-2026-11-28` (pushed; not
merged). "REVIEW" = implemented and tested on Windows, review pending; it is
not DONE. This table supersedes the statuses of the same IDs further down.

| ID | Status | Implemented and tested in this session | Still missing |
| --- | --- | --- | --- |
| F1-01 | REVIEW | First implementation commit; OpenAPI contract and generated web types with drift checks; isolated browser-test runner | Clean-machine run of the install path |
| F1-02 | REVIEW | Migrations `0004`–`0006` (RLS, composite FKs); upgrade from `0003` with data tested; both application databases upgraded after a backup | — |
| F1-03 | REVIEW (partial) | Brand goals: API, validation, permissions, optimistic concurrency, audit, UI (EN/ES); 33 tests + browser test | User/membership management; password change |
| F1-04 | REVIEW | Unchanged; R1–R3 regression tests still pass | — |
| F1-05 | REVIEW (partial) | Budgets, reservations, ledger, reconciliation, job-end trigger, expiry sweep, internal view (EN/ES); 29 tests with a fake provider | No real metered provider uses it yet; rate cards, allocation, invoices are F2-05; provisional policies need the owner (ADR-014) |
| F1-06 | REVIEW | Asset store, streamed uploads with limit and content checks, authorized download, immutability, export/restore with verification, cleanup tool, UI (EN/ES); 55 tests + browser tests | Retention/deletion policy (F0-06); storage quota; restore on a second machine |
| F1-07 | BLOCKED (partial) | Edge and Chrome: 32 browser tests on the Compose engine | Real Safari (needs a Mac and authorized remote access); Codex review of this branch; items above |

Suite on Docker Compose: backend 233 passed, web typecheck + 4 unit tests,
Edge + Chrome 32 passed. VS-01 is **not complete**. Next: Codex review of the
branch; owner decisions listed in the handoff.

## Follow-up review — 2026-11-27

Codex accepts corrections R1/R2 (F1-04), R3 (F1-05) and runtime repair (F1-01).
Independent validation: 112 backend tests, typecheck, 3 i18n tests and 3 review
probes pass on portable PostgreSQL using project Python 3.12.13. See
docs/reviews/2026-11-27-vs01-followup.md. These findings are closed; existing
feature gaps and unexecuted platform/operational checks remain open. No commit
made in the follow-up review; changes are ready for an implementation commit,
not for declaring VS-01 complete.


## Review corrections — 2026-11-27 (Claude Code): REVIEW, awaiting Codex

Evidence: [docs/sessions/2026-11-27-02.md](docs/sessions/2026-11-27-02.md).
Uncommitted. This supersedes the "requires corrections" notes in the block
below; statuses in the table further down still say REVIEW, which is correct.

| Item | Status | Result |
| --- | --- | --- |
| R1 cancellation vs failure (F1-04) | REVIEW | Fixed in `queue.fail_attempt`; 12 tests incl. both concurrent orders and real-worker crash/shutdown |
| R2 lease expiration (F1-04) | REVIEW | Row lock + `clock_timestamp()` guard on every worker write; 21 tests incl. expiry during a lock wait |
| R3 abandoned-attempt usage (F1-05) | REVIEW | Migration `0003`; 7 tests + upgrade test from an existing 0002 database |
| Python environment (F1-01) | REVIEW | Runtime moved to `.local\python`; `doctor.ps1` detects the failure mode. Needs confirmation from Codex's own process |
| Suite | — | Backend 112 passed, i18n 3, Edge + Chrome 20 (Compose); backend 112 (portable); review probes 3 passed |

Still open for VS-01: follow-up review and first commit; real Safari; owner's
database engine choice; F1-03/F1-05/F1-06 feature gaps.

## Codex review — 2026-11-27: changes requested

F1-04 requires corrections R1/R2 (cancel-versus-failure race and expired lease
guards); F1-05 requires R3 (unknown usage for abandoned attempts). All three
were reproduced against a dedicated review database. F1-01 also needs repair
of the local venv launcher: referenced Python 3.12.13 is missing. See
[review report](docs/reviews/2026-11-27-vs01.md). Do not treat the previous
green suite as covering these cases. No implementation commit made; VS-01
remains open. Fix and rerun tests before the next integration review.


## Status after VS-01 implementation session (2026-11-26)

English from here on for new entries (owner's instruction). This block is the
current state; the table below keeps the original task text, with statuses
updated. REVIEW means implemented and tested on Windows, awaiting Codex review;
it is not DONE. Evidence: docs/sessions/2026-11-26-01.md. Owner: Claude Code
session 2026-11-26-01, base commit e9802df, work uncommitted in the shared tree.

| ID | Status | What exists | What is missing |
| --- | --- | --- | --- |
| F0-04 | REVIEW (partial) | Versions resolved from registries, `uv.lock` and `pnpm-lock.yaml`, licenses read from installed packages, `pnpm audit` clean | Python advisory audit, SBOM, image digest |
| F0-05 | REVIEW (partial) | Docker Desktop 4.100.1 installed by the owner on 2026-11-27; Compose database run and tested, image pinned by digest. Portable PostgreSQL 17.12 also available (ADR-010 proposed) | Owner choice of server engine; pgvector; start after reboot |
| F1-01 | REVIEW | Git repo, scaffold, isolated Python/Node deps with locks, PowerShell doctor/bootstrap/start/stop | Clean-machine run of the install path |
| F1-02 | REVIEW | Migrations from empty and stepwise, roles, RLS, composite FKs, two-tenant fixtures; 14 DB isolation tests; full suite also passed on the Compose engine (2026-11-27) | — |
| F1-03 | REVIEW (partial) | Login, revocable sessions, CSRF, RBAC, organizations, brands (API + UI), negative tests | Goals; user/membership management; password change |
| F1-04 | REVIEW | Queue with claim/lease/fencing/heartbeat, cancellation of the process tree, bounded retry, dead-letter; crash and stale-commit tests | — |
| F1-05 | REVIEW (partial) | Audit events, usage events with NULL + reason, job/result/usage views | Budget reservations; cost dashboard |
| F1-06 | TODO (partial) | Database backup/restore scripts with checksum; restore test | Asset store, uploads, asset export |
| F1-07 | BLOCKED (partial) | End-to-end demo on Windows; Edge and Chrome browser tests | Real Safari (needs a Mac and authorized remote access); items above |

VS-01 is not complete. Next executable tasks: Codex review; owner choice of
database engine; then the F1-03/F1-05/F1-06 gaps or F2-01.

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

## Cambios efectivos del backlog (ADR-009)

- F0-05: comprobar Docker/Compose en Windows. Eliminar identificación de Mac, imágenes ARM64 y pruebas de instalación Mac como dependencias.
- F1-01: scaffold y scripts PowerShell Windows; eliminar scripts POSIX y matrix CI multiplataforma del alcance.
- F1-07: aceptación con servidor Windows, aislamiento, jobs y restore en Windows. Mac solo cliente web.
- F2-02: priorizar Claude Code OAuth en host Windows con datos sintéticos; sin pruebas CLI Mac/Linux. Codex queda como adaptador posterior del plan, sin bloquear el primer slice IA.
- F4-02: render CPU Windows y aceleración opcional; reproducción Safari/Chrome desde cliente Mac. Eliminar render local Mac.
- F6-02: acceso remoto autenticado necesario antes de la demo compartida, backups y recuperación Windows; eliminar restore cruzado Mac.
- F7-01: fuera del alcance y sin trabajo Linux planificado. No construir despliegue futuro anticipadamente.
- Próxima tarea ejecutable: diagnóstico técnico Docker/Compose; después scaffold de VS-01. No pedir nuevamente aprobación del alcance funcional ni de esta topología.

## Repriorización propuesta de piloto compartido

ADR-008: priorizar PC servidor Windows → navegador Mac → futuro Linux. F0-05: verificar motor Docker existente (Desktop aparece en Inicio); Mac local completo deja de ser bloqueo del piloto si se adopta la propuesta. F1-07/F4/F6: distinguir smoke servidor Windows y pruebas Safari/Chrome remotas de ejecución local Mac aplazada. Adelantar diseño de acceso remoto autenticado de F6-02 antes de invitar a la socia. F0-08: OAuth Claude elegido, queda principal/condiciones compartidas y login real. F3-01: presupuesto tentativo Apify 20 USD/mes, pendiente de Actor/límites y verificación de cuenta. No hay ejecución ni gastos autorizados por este cambio documental.


Actualizado: 2026-11-25. Todas las tareas de implementación están pendientes de revisión del plan. Estados: DONE (con evidencia), READY (dependencias resueltas), TODO (no iniciada), BLOCKED (impedimento concreto), REVIEW (artefacto preparado). No interpretar documentación como funcionalidad implementada.

Cada ID requiere responsable, rama/base, archivos asignados y evidencia al activarse. Ahora el único responsable activo es la sesión de planificación, y no existe Git. Las dependencias de una fase incluyen su puerta de salida, además de las indicadas por tarea.

| ID / estado | Tarea y subtareas | Depende de | Aceptación y pruebas |
| --- | --- | --- | --- |
| F0-01 DONE | Leer seis documentos; inventariar workspace, herramientas, auth sin secretos | — | ENVIRONMENT_AND_RESEARCH.md; confirmar ausencia de código/Git y límites de inspección |
| F0-02 DONE | Confirmar alcance con propietario; registrar skill y Mac pendientes | — | Alcance aprobado por socia según propietario; no fingir recepción de skill ni datos del Mac |
| F0-03 REVIEW | Plan, backlog, contratos preliminares y ADRs; protocolo de sesiones | F0-01 | Documentos enlazados; propuesta reversible; sin implementación |
| F0-04 REVIEW (partial) | Resolver stack; auditar librerías auth/secretos, licencias transitivas, releases y avisos de seguridad; fijar locks/digests | Revisión plan | Matriz exacta instalada en entornos limpios; SBOM/avisos; ninguna dependencia flotante de producción |
| F0-05 BLOCKED | Elegir backend Docker Windows; identificar Mac; comprobar imágenes ARM64/AMD64 | B01/B02 | Docker/Compose + extensión vector operativos en ambos; manifiestos registrados; sin emulación obligatoria |
| F0-06 TODO | Cerrar RBAC, amenazas, política de retención y salida de datos; elegir almacén de secretos por SO | F0-03 | Revisión de escenarios de fuga/SSRF/injection; flujo revocación/restore; sin claves en repositorio |
| F0-07 BLOCKED | Recibir skill de socia; inventariar reglas, herramientas, ejemplos y derechos; construir rúbrica | B03 | Revisión con socia, casos de prueba autorizados y criterios creativos explícitos |
| F0-08 BLOCKED | Precisar planes IA y principal de ejecución; términos uso local/compartido y límites | B04 | Matriz permitido/pendiente por proveedor y topología; no deducir autorización contractual del login |
| F1-01 REVIEW | Repo local y scaffold; Python aislado, pnpm/uv locks; scripts doctor/bootstrap/start/stop y CI | F0-03/F0-04 | Instalación limpia y paths Unicode/espacios Windows/Mac; test Linux de lógica portable; secretos ignorados |
| F1-02 REVIEW | Compose DB, schemas, Alembic, roles DB, RLS y fixtures dos tenants | F1-01/F0-05 | Migración desde vacío y desde versión anterior; rol app no evade RLS; FKs cruzadas rechazadas |
| F1-03 REVIEW (partial) | Login/sesiones/RBAC; organización, marca y objetivo con UI/API | F1-02/F0-06 | E2E login, logout/revocación, CSRF y permisos negativos en lectura/escritura |
| F1-04 REVIEW | Cola DB; claim/lease/fencing, heartbeat, cancelación, reintento acotado y dead-letter | F1-02 | Dos workers compiten sin doble efecto; matar worker, recuperar lease, rechazar resultado obsoleto; cancelar árbol de procesos |
| F1-05 REVIEW (partial) | Ledger básico, auditoría, reservas y vista de job/resultado | F1-03/F1-04 | Eventos únicos, acceso tenant, null explícito; cancelación libera reservas; concurrencia no sobreasigna presupuesto |
| F1-06 TODO (partial) | Asset store local; manifest/hash, upload con límites; export/restore sin secretos | F1-02/F1-03 | Traversal y symlink denegados; originales intactos; restaurar DB+assets consistente; detectar checksum corrupto |
| F1-07 BLOCKED (partial) | Integrar demo VS-01 y matriz de instalación | F1-03..06 | Snapshot determinista end-to-end; evidencia Windows/Mac; instalación desde cero y restore cruzado |
| F2-01 TODO | AIProvider y proveedor fake; detección versión/auth/capacidades; errores tipados | F1-07/F0-08 | Fake reproduce timeout, auth_required, salida malformada, rate limit y uso ausente sin llamadas externas |
| F2-02 BLOCKED | Adaptadores Codex/Claude; JSON schema, proceso aislado, cancelación y cuotas por usuario | F2-01/B04 | Smoke real con datos sintéticos autorizados en Windows/Mac; cero tokens internos leídos; validar status además de exit code |
| F2-03 TODO | Registry skills; hashes, allowlists, DAG y router; benchmark ciego de candidatos | F2-02 | Selección reproducible; caída de proveedor sin fuga/fallback no autorizado; escalado y concurrencia limitados; calidad mínima aprobada |
| F2-04 TODO | Memoria versionada, full-text, embeddings local evaluado, retrieval y context manifest | F1-02/F2-01/B05 | Fixture histórico con fechas/conflictos; recuperar evidencia correcta; tenant adversarial; recall medido con umbral acordado |
| F2-05 TODO | Uso normalizado, suscripciones, rate cards, asignación, reconciliación y dashboard interno | F1-05/F2-02 | Factura sintética reconciliada; shared research asignado una vez; proyección no suma como gasto; null no convertido a cero |
| F2-06 TODO | VS-02 brief de marca con memoria, salida validada y revisión humana | F2-03..05 | Decisión antigua citada, esquema válido, feedback con scope, métricas coste/calidad; sin publicación |
| F3-01 BLOCKED | Seleccionar Actor Apify/version/schema/precio; permisos fuentes, caché, cuotas y retención | F2-06/B06 | Contratos con fixtures; run autorizado con límite; registrar costes y procedencia; no actor arbitrario por LLM |
| F3-02 TODO | Research normalizado, dedup, baseline y clasificación de evidencia | F3-01 | Duplicado no duplica coste atribuible; dato ausente no cero; datos privados nunca en caché pública |
| F3-03 TODO | Escenas/audio/transcripción/frame sampling adaptativo y evaluación multimodal | F3-02/B05 | Evaluar material con derechos; cortes y eventos relevantes cubiertos; precisión y coste medidos CPU; sin promesas de causalidad |
| F3-04 TODO | VS-03 oportunidades, guion, brief de rodaje, calendario y chat contextual | F3-03 | Fuentes enlazadas; tenant/cliente explícito; hechos vs hipótesis; aceptación humana registrada |
| F4-01 BLOCKED | Contrato EDL definitivo, validadores y prototipo creativo mínimo | F0-07/F3-04 | Reglas de socia mapeadas a operaciones soportadas; rechazar assets/rangos/herramientas no permitidos |
| F4-02 TODO | Render CPU, subtítulos/audio, previews y QA; aceleración opcional/fallback | F4-01 | Render real Windows/Mac, H.264/AAC reproducible funcionalmente; medir sync/duración; fallo GPU cae a CPU |
| F4-03 TODO | Edición perfil y adaptación de referencia; versiones y caché de segmentos | F4-02 | Ambos modos con material propio; rights manifest; cache invalida por inputs/perfil/modelo; render completo si parcial inviable |
| F4-04 TODO | Reproductor, comentarios timestamp, corrección escrita, comparación, revert y aprobación | F4-03 | Safari/Chrome reales; corrección preserva versión; cambio relevante invalida aprobación; sin timeline manual |
| F5-01 BLOCKED | Seleccionar login/API Meta, app, scopes, review, secretos y cuenta test | B07/F0-06 | Consentimiento y renovación/revocación probados; permisos/version reales registrados; mocks no cierran tarea |
| F5-02 TODO | Scheduler durable, zona horaria/DST, outbox y publicación/reconciliación | F4-04/F5-01 | Solo versión aprobada; timeout tras aceptación no duplica; cuenta equivocada bloqueada; expiración manejada |
| F5-03 TODO | Insights, snapshots, objetivos/conversiones, informes y experimentos | F5-02 | Permisos/métrica/periodo trazables; unavailable distinto de cero; ventas no inferidas de likes |
| F5-04 TODO | Comparar con baseline Metricool usando funciones reales de la agencia | F5-03 | Tabla de sustitución/parcial/fuera de MVP con evidencia; no retirar Metricool por paridad supuesta |
| F6-01 TODO | Piloto con socia; ejecución local, material autorizado y conjunto representativo | F1..F5 completas | Rúbrica creativa acordada; aceptación, revisiones, horas y coste por aprobado medidos sin cuota prometida |
| F6-02 TODO | Acceso remoto opcional, hardening, borrado, backup y recuperación operativa | F6-01/autorización remoto | HTTPS/VPN aprobado; restauración ensayada; secretos reautorizados; controles de egress/SSRF y logs comprobados |
| F6-03 TODO | Cierre de piloto y priorización por evidencia | F6-01/F6-02 | Aprobación de operación, límites/documentación/handoff; problemas pendientes visibles |
| F7-01 TODO (fuera MVP) | ADR de despliegue Linux, storage remoto, workers y capacidad | Piloto + nueva decisión | Plan de migración/reversión, backup portable, smoke Linux; billing requiere alcance independiente |

## Definition of Done

Una tarea solo pasa a DONE con criterio aceptado, tests pertinentes ejecutados, evidencias con SO/arquitectura/versiones, revisión, documentación y riesgos residuales. “No ejecutado” no equivale a “pasa”. Las decisiones de negocio/creativas pendientes no se resuelven suponiendo aprobación. No cerrar fases de plataforma con pruebas exclusivamente de navegador remoto.
