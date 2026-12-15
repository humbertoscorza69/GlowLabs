# Registro de decisiones

## Product direction — 2026-12-01: managed Apify and client-authorized Meta

The owner intends to include Apify-backed research in future GlowLabs
subscriptions. GlowLabs operators manage the provider credential internally;
customers do not supply an Apify account or token. Plan for server-side
secret storage and rotation, tenant-scoped metering and limits, and a
customer-visible usage allowance. Keep internal provider costs separate
from customer allowances. Prices, included amounts, renewal rules and
future plan tiers remain open. No commercial billing in the current MVP.

For Meta, an authorized GlowLabs operator should be able to generate a
connection link for a specific client brand and deliver it manually. An
authorized client can also initiate the flow from their own dashboard.
The client grants access on Meta. The callback must bind consent to the
intended organization and brand. Publication still requires human approval.
Verify official provider requirements before implementation. This decision
does not authorize live provider calls, spending or deployment.

## ADR-009 — ACEPTADO: alcance operativo definitivo para el piloto

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

Sustituye ADR-008 y los requisitos previos de instalación Mac/objetivo Linux para este alcance. La confirmación es explícita del propietario en esta sesión.

## Revisión de topología — 2026-11-25, seguimiento

ADR-008 — PROPUESTO COMO NUEVA PRIORIDAD por el propietario: PC Windows como servidor inicial, socia con navegador y cuenta propia de GlowLabs, futuro servidor Linux. Recomendación técnica favorable para el piloto. Esto aplazaría la instalación completa macOS y su puerta de aceptación, manteniendo pruebas Safari/Chrome en Mac y portabilidad de código hacia Linux. Es una revisión explícita del requisito anterior, no una afirmación de que acceso web equivale a ejecución local. Hasta resolver esta propuesta, las exigencias previas de instalación Mac quedan como alcance a revisar, no como trabajo urgente a duplicar.

Acceso propuesto: HTTPS autenticado mediante túnel con control de acceso, o VPN privada; proveedor, dominio y condiciones pendientes. No se autoriza con esta conversación abrir puertos ni activar acceso remoto. Preparar recuperación tras reinicios, backups externos al disco de trabajo, límites de render y medición de subida de Internet. Si PC/Internet se detienen, la instancia no estará disponible.

Confirmado por propietario: Claude Code con login OAuth oficial como integración elegida; no API keys IA. No implica retirar Codex sin decisión adicional. OAuth resuelve el método de autenticación, no por sí solo las condiciones de uso por varios usuarios; revisar principal de ejecución y contrato antes de habilitar tareas compartidas. No extraer tokens.

Confirmado por propietario: cuenta Apify existente, presupuesto tentativo de 20 USD/mes. No se han verificado saldo, plan ni consumo. Proponer reservas por run, alertas y bloqueo de nuevos runs al agotar presupuesto; el precio y límites del Actor se validarán antes de ejecutar. No es autorización para gastar ahora.

Docker: el propietario confirma instalación y una segunda inspección encuentra `Docker Desktop` en Get-StartApps (AppID Docker.DockerForWindows.Settings). CLI/motor/Compose siguen pendientes de verificación. Sustituye cualquier interpretación anterior de “Docker no instalado”.

## Confirmadas por el propietario
- Desarrollo Windows 11; ejecución local completa en Windows y macOS para pruebas; interfaz exclusivamente web; producción futura Linux.
- MVP Instagram; arquitectura multi-tenant y ampliable a SaaS.
- Edición automática en dos modos; revisión, comentarios y feedback, sin editor manual.
- Aprobación humana antes de publicar.
- Automatización programada y tareas manuales coexistentes.
- Claude Code/Codex CLI con sesiones oficiales locales, sin API keys de IA en MVP; Meta OAuth es independiente.
- Skills bajo demanda, agentes efímeros, model routing, memoria persistente selectiva.
- Medición interna de costes desde el inicio, incluso si nunca se comercializa; calidad antes que ahorro marginal.
- Billing, planes, créditos y precios comerciales aplazados hasta disponer de datos.
## Propuestas técnicas a validar
Next.js, FastAPI, Postgres/pgvector, workers DB-backed, almacenamiento local abstraído, túnel HTTPS/VPN, FFmpeg/Remotion/Whisper. Contratos y esquema definitivos tras inspección. No asumir que propuestas equivalen a versiones o dependencias instaladas.
## Pendientes y blockers
- Aprobación funcional resuelta el 2026-11-25 según confirmación del propietario; prioridad técnica inicial VS-01 propuesta para revisión.
- Obtener/inspeccionar skill de edición y material de prueba autorizado.
- Verificar repo instagram-skills, licencias, APIs Meta, Apify, Metricool, CLI y términos de uso compartido.
- Elegir acceso remoto seguro y estrategia de auth/secretos; confirmar conectividad y disponibilidad del host compartido.
- Validar modelos disponibles, telemetría CLI, capacidades multimodales y calidad real.
- Definir políticas de retención, fuentes de conversiones, frecuencia de automatizaciones, presupuestos y límites a partir de pruebas.
- Inspección realizada el 2026-11-25: solo handoff documental inicial; sin código ni Git. Ver ENVIRONMENT_AND_RESEARCH.md.

## Actualización confirmada: multiplataforma
- Windows 11 y macOS deben ejecutar la plataforma completa localmente durante pruebas; Linux será el destino de producción.
- Interfaz exclusivamente web en todos los casos. Instancia compartida opcional, no obligatoria.
- Instalaciones independientes sin sincronización automática en MVP; export/restore portable y reautorización de secretos.
- CPU baseline, aceleración opcional según hardware; soporte ARM64/AMD64 sujeto a verificación de dependencias.
- Pendiente: modelo/arquitectura exacta del Mac, versiones instaladas y validación real de CLI, Docker y multimedia en ambos hosts.

## Confirmaciones de sesión — 2026-11-25

- El propietario declara que la socia ya aprobó todo el alcance. Skill de edición pendiente de entrega, no sustituida por instagram-skills.
- El propietario pide que funcione en cualquier Mac, sin conocer el modelo. Se mantiene el objetivo Intel/Apple Silicon; el soporte acreditado depende de versiones mínimas y pruebas reales. No se restringe silenciosamente a ARM64 ni se promete hardware sin soporte.
- Ambos usan Claude con un plan declarado de 100 USD. Nombre contractual, modalidad, moneda de facturación definitiva y uso local/compartido por confirmar. El plan ChatGPT no está identificado. Codex local reporta login ChatGPT; Claude CLI no autenticado.
- Esta sesión autoriza inspección, investigación y planificación/documentación. La implementación se presenta primero al propietario; no ha comenzado.

## ADR-001 — Monolito modular y contratos versionados

Estado: PROPUESTO. Contexto: UI, datos y multimedia requieren stacks distintos sin complejidad distribuida prematura.
Propuesta: Next.js + FastAPI + PostgreSQL/pgvector; SQLAlchemy/Alembic; OpenAPI/JSON Schema y cliente generado. Alternativas: backend TypeScript único o microservicios completos. Consecuencia: dos runtimes, compensados por contratos y toolchains fijados. Validación: VS-01 y migraciones/aislamiento en Windows/Mac. Reversible antes de scaffold; no implica usar todas las versiones candidatas sin resolver compatibilidad.

## ADR-002 — Infraestructura Compose y ejecución host

Estado: PROPUESTO, desarrolla requisito confirmado. DB en Compose; web/API/worker locales inicialmente. CLI oficiales en host del usuario autenticado; workers persistentes, sesiones de agentes efímeras. Evita asumir credenciales dentro de Docker. Windows puede usar Hyper-V sin imponer WSL; verificar antes. Docker no detectado y virtualización no verificada; no instalar ni habilitar automáticamente.

## ADR-003 — Aislamiento multi-tenant con defensa en profundidad

Estado: PROPUESTO. Organization keys/FKs compuestas, RLS con rol restringido, RBAC y storage/cache/retrieval por scope. Alternativa solo filtros de aplicación rechazada como propuesta por riesgo de omisión. Coste: más tests y disciplina de contexto transaccional. Criterio: pruebas negativas API/SQL/worker y ausencia de acceso con contexto vacío. Un workspace por job no sustituye sandbox del SO.

## ADR-004 — Cola PostgreSQL con fencing e idempotencia

Estado: PROPUESTO. Jobs/steps durables, leases, heartbeat, token de generación y outbox; entrega al menos una vez. Alternativas Redis/Temporal aplazadas hasta evidencia de necesidad. Beneficio: menos infraestructura. Riesgo: implementar correctamente concurrencia/recuperación; validar crash y confirmación obsoleta. No garantizar exactly-once de APIs externas.

## ADR-005 — Ledger desde VS-01 y memoria independiente

Estado: PROPUESTO, desarrolla requisitos confirmados. Eventos append-only; consumo desconocido null; separar gasto, asignación y proyección; reservas atómicas. Memoria relacional versionada y retrieval autorizado con manifest. Embeddings local pendiente de evaluación/licencia. No extraer facturación ni tokens internos de CLI para completar campos ausentes.

## ADR-006 — Integraciones condicionadas a evidencia

Estado: PROPUESTO. CLI oficial por principal autorizado, sin habilitar consumo compartido por defecto. FFmpeg CPU como primer candidato; Remotion opcional tras revisión de licencia. instagram-skills MIT solo como fuente auditable, sin instalar Publora ni adoptar sus supuestos. Meta publicación requiere resolver entrega de media accesible al proveedor con autorización; no exponer localhost. F0-08/F3-01/F5-01 son puertas de validación, no cambios al alcance sin API keys IA.

## ADR-007 — Coordinación por tarea y evidencia de plataforma

Estado: PROPUESTO. Backlog por ID, worktree/rama por tarea después de crear Git, integrador único para contratos/migraciones/locks, handoff por sesión. Pruebas Windows/macOS desde primer slice; Linux en CI y smoke futuro. No declarar soporte Intel/ARM64 por compilar en una sola arquitectura. Véase SESSION_PROTOCOL.md.

## Proposals from the VS-01 implementation session (2026-11-26)

Written in English per the owner's instruction for new technical documentation.
All four are PROPOSED: implemented reversibly in VS-01, pending owner/Codex
review. Evidence in docs/sessions/2026-11-26-01.md.

### ADR-010 — PROPOSED: portable PostgreSQL as the development database while Docker is absent

Context: Docker Desktop is not installed on the server PC (uninstalled
2026-09-30; only a dead Start menu shortcut remained), so ADR-002's Compose
database could not run. Proposal: keep Compose as the intended engine
(`infra/compose/compose.yaml`, selected with `GLOWLABS_DB_ENGINE=docker`) and
allow the official PostgreSQL Windows binaries, unpacked inside the repository
folder and bound to loopback, as a second engine (`portable`, currently the
default). Same roles, migrations and scripts for both. The owner approved the
download for this session. Consequences: no admin rights or machine-wide
install; not a Windows service, so no start at boot; no pgvector in that build.
Open: whether to reinstall Docker Desktop (license terms and install are the
owner's decision) or to make a natively installed PostgreSQL the server
engine. Validation still missing: the Compose path has never been run.

Update 2026-11-27: the owner installed Docker Desktop 4.100.1 and the Compose
path was run and passed the full suite (addendum in
docs/sessions/2026-11-26-01.md). Both engines now work. Still open, owner's
decision: which engine the server uses. `.env.example` keeps `portable` as the
default until that is decided.

### ADR-011 — PROPOSED: one Python project for API and worker

IMPLEMENTATION_PLAN sketched `services/api` and `services/worker` as separate
trees. VS-01 uses one project, `services/backend`, with one package and two
entry points (`glowlabs.api.app`, `glowlabs.worker.main`) that share the queue
module and run as separate processes with separate database roles. Reason: the
queue contract is used by both sides and one lockfile avoids version drift.
Reversible: the packages have no circular imports and can be split later.

### ADR-012 — PROPOSED: job handlers run in a child process inside a Windows Job Object

Develops ADR-004. Each attempt runs in a child process without database
credentials in its environment; the worker keeps the lease and commits under
the fencing token. On Windows the child tree is placed in a Job Object, which
provides whole-tree termination for cancel/timeout, termination if the worker
itself dies, and exact CPU/memory accounting. This is the pattern intended for
the official CLI adapters in F2. Windows-specific by design (ADR-009); on other
systems the runner falls back to a process-tree sweep and records resource
figures as not measured.

### ADR-013 — PROPOSED: same-origin web proxy and cookie sessions

The browser talks only to the Next.js origin; a route handler forwards `/api/*`
to FastAPI on loopback. Sessions are opaque random tokens in an HttpOnly
SameSite=Lax cookie (digest stored, revocable), with a per-session CSRF token
and an Origin allow-list. No authorization logic lives in the web tier.
Password hashing: Argon2id through argon2-cffi. Before remote access: serve
over HTTPS, set `GLOWLABS_COOKIE_SECURE=true`, move the login throttle out of
process memory.

### ADR-014 — PROPOSED: operational budgets hold estimates, record actual charges, and reconcile unknowns

Session 2026-11-28-01. Full semantics in `docs/budgets.md`. A budget is a limit
per organization, category, optional provider and calendar month. A metered
operation reserves an estimate before it runs (atomic per budget, idempotent
per operation key) and afterwards settles with the actual charge or is
released. A dispatch marker committed before the request is sent decides what
recovery may do: never dispatched can be released; dispatched with an unknown
outcome becomes `reconciliation_required` and keeps holding its estimate until
an owner or admin resolves it. Estimates and actual charges are separate and
never summed as spending; unknown is never zero; a fixed subscription is not a
per-call charge and uses no budget. A job reaching a final state closes its
open reservations by trigger; an expired lease alone does not.

Provisional business policies awaiting the owner: calendar-month periods, the
category list (`ai_inference`, `research`, `media_processing`, `other`), a
24-hour reservation lifetime, owner/admin-only visibility, limits may be
lowered below what is committed, no carry-over and no currency conversion.
Not built: rate cards, cost allocation across clients, invoices (F2-05), and
any real provider adapter.

### ADR-015 — PROPOSED: local asset store addressed by IDs, raw-body uploads, no deduplication

Session 2026-11-28-01. Originals live under a configurable root outside the
web application, in `assets/<organization>/<asset>`; the path contains only
UUIDs, the file name is metadata. Every directory level is checked for links
and reparse points. Upload is the raw request body (file name in a header)
rather than a multipart form: it streams with bounded memory and needs no
extra parser dependency. The media type is detected from content against an
allow-list. The file is finalized first and the row inserted last; a file
without a row is invisible and is handled by a cleanup tool that quarantines
rather than deletes. Rows and files are immutable for runtime roles. There is
no deduplication, within or across tenants, so an upload can never reveal that
content already exists; the cost is duplicate storage. Export format
`glowlabs.export` version 1 takes the dump and the asset list from one
database snapshot; restore requires a new database and an empty directory.

Open points for the owner or later phases: retention and deletion policy
(F0-06) — nothing can be deleted through the application yet; a per-tenant
storage quota; the default 200 MiB upload limit; malware scanning is not done;
object storage remains a later decision (the store is one small class).

### ADR-016 — PROPOSED: OpenAPI contract and generated web types are committed and checked

Session 2026-11-28-01. Every JSON endpoint declares a response model.
`contracts/openapi.json` is generated from the code and committed;
`apps/web/src/lib/api-types.gen.ts` is generated from it with
openapi-typescript 7.13.0 (MIT, development dependency only). The backend and
web test suites fail when either file is stale; `scripts\contract.ps1`
regenerates both. The web client still uses its own small `fetch` wrapper;
only the types are generated.

### ADR-017 — PROPOSED: browser tests run on an isolated stack

Session 2026-11-28-01. `scripts\e2e.ps1` runs the Edge and Chrome tests
against a disposable database (`glowlabs_e2e`) and storage directory, through
a test-only override of settings in the process environment
(`GLOWLABS_TEST_OVERRIDES`, read by `scripts\_common.ps1`). `.env` is never
edited and the application database receives no test data. The same mechanism
selects the Docker Compose engine for a run (`-Engine docker`).

### ADR-018 — PROPOSED: provider operation identity and request fingerprint for budget reservations

Session 2026-11-30-01, correcting review findings FND-R1 and FND-R2. Rules:
[docs/budgets.md](docs/budgets.md), "Operation identity". The caller's
`operation_key` stays tenant-scoped and is never sent to a provider. Each
reservation gets a `provider_operation_id` (`glr1-<reservation UUID>`)
assigned by a database trigger and immutable; execution and lookup use only
that. Each reservation stores a versioned SHA-256 fingerprint of its canonical
semantic request (operation type and version, financial terms, request
inputs); the raw request is not stored. Reusing a key with a different
fingerprint is the existing `operation_key_reused` conflict.

Alternatives not taken: prefixing the caller key with the organization
(still caller-controlled, and long keys can exceed provider limits); a keyed
hash (needs a managed secret and its rotation; revisit if requests with
guessable content ever need protection from people who can read the table).

Compatibility: reservations from before migration `0007` are marked
`legacy_operation_key`, are not rewritten, and fail closed on reuse. The
metered-adapter protocol keeps its shape, but its first argument is now the
provider operation identity; the request passed to `run_metered` must follow
the fingerprint input contract (no floats).

### ADR-019 — PROPOSED: the web proxy bounds every request body by endpoint

Session 2026-11-30-01, correcting review finding FND-R3. The proxy route
chooses the limit from the endpoint (POST to a path ending in `/assets` is a
file upload, streamed, `GLOWLABS_UPLOAD_MAX_BYTES`; anything else is read
into memory up to `GLOWLABS_PROXY_JSON_MAX_BYTES`, default 1 MiB). Content-Type
plays no part. Content-Length is used only to refuse early; received bytes are
always counted, and a body longer or shorter than its declared length is
refused. All upstream calls use the Node HTTP client with a timeout
(`GLOWLABS_PROXY_TIMEOUT_MS`, default 120 s, 504 on expiry); a client
disconnect destroys the upstream request.

Consequences: a new upload endpoint must end in `/assets` or be added to
`isAssetUpload`; otherwise it is held to the small limit, which is the safe
failure. The API itself still has no general limit for JSON bodies: it is
bound to loopback and reached only through this proxy. Add one in the API if
that ever changes.

### ADR-020 — PROPOSED: request fingerprint version 2 (exact decimals) and the policy for stored version 1

Session 2026-11-30-02, correcting review finding FND-R2a; amends ADR-018.
Rules: [docs/budgets.md](docs/budgets.md), "Fingerprint versions". Version 1
canonicalized `Decimal` values with `Decimal.normalize()`, which rounds to the
active decimal context. Version 2 builds the text from the value's sign,
digits and exponent, without arithmetic, as coefficient and exponent
(`15e-1`). All new reservations are written as `v2`; migration `0008` only
widens the format check.

Stored `v1` fingerprints are not rewritten and not reinterpreted. A `v1`
reservation is verified with the unchanged `v1` form when the incoming
request holds no `Decimal` (where `v1` was exact); otherwise the key is
refused (`operation_key_fingerprint_unverifiable`) and the reservation closes
by the existing rules.

Alternatives not taken: recomputing stored fingerprints (impossible: the
request is not stored, by design); refusing every `v1` reservation (safe and
simpler, but would break retries of operations that were never affected by
the defect); comparing `v1` with the old rounding code under a pinned
context (would keep the collision for the rows it applies to). Plain
positional notation for `v2` was rejected because its length grows with the
exponent.

### ADR-021 — PROPOSED: a downgrade that would strand data is refused, not approximated

Session 2026-11-30-03, correcting review finding FND-R2b; amends ADR-020.
Procedure: [docs/budgets.md](docs/budgets.md), "Rolling back migration 0008".
The downgrade of migration `0008` locks `budget_reservations`, and if any row
carries a fingerprint that revision `0007` does not accept, in any state, it
raises and the transaction rolls back: revision, constraints and rows are
unchanged. Otherwise it installs the validated `v1`-only check, which is
exactly the schema of `0007`.

Alternatives not taken: a `NOT VALID` check (the defect: PostgreSQL still
applies it to every later update of the old rows); keeping the wide check
after the downgrade (a "0007" that is not 0007, and the older application
code cannot interpret `v2`, so it would refuse those keys or, for a changed
canonical form, misjudge them); converting or deleting `v2` rows (the
request is not stored, and reservations are financial records).

The correction edits the `downgrade()` of `0008` itself. A downgrade runs the
code of the revision being left, so a later migration cannot repair it; the
`upgrade()` of `0008` is unchanged, and `0008` had not been applied to either
application database. General rule adopted for later migrations: a downgrade
either restores the previous schema completely or refuses atomically.
`glowlabs.db.migrate` gains an explicit `--downgrade REVISION`; earlier
handoffs quoted an `alembic downgrade` command that this repository cannot
run (there is no Alembic configuration file).

### ADR-022 — PROPOSED: the application refuses to start on a schema it does not match

Session 2026-12-01-02 (F1-01). `glowlabs.db.schema_check` compares the
database's Alembic revision with the newest revision in the code and reports
`compatible`, `outdated`, `unexpected` or `unavailable`, each with the
recovery commands (README, "The code and the database schema must match").
`start.ps1` runs it before starting anything, the API and the worker run it
themselves before serving, `doctor.ps1` reports it. It is read-only and runs
as the restricted application or worker role: migration `0009` grants those
roles `SELECT` on `alembic_version` and nothing else. A database older than
`0009`, where that grant does not exist, is by that fact `outdated`.

Not taken: migrating automatically at start (a migration is a decision with
a backup before it); checking with the schema owner's credentials inside the
API (the owner role stays out of the serving processes); a check on every
request (the revision does not change under a running application unless
someone migrates, which is done with the application stopped).

### ADR-023 — PROPOSED: account administration, invitations and password change

Session 2026-12-01-02 (F1-03). Full description: [docs/accounts.md](docs/accounts.md).
No onboarding or member-management design existed; these are the
implementer's reversible proposals, **not approved by the owner**:

1. Authority: an owner manages every member; an administrator manages only
   editors, reviewers and viewers and assigns only those roles; nobody else
   sees members. An organization always keeps one active owner.
2. A membership is revoked, never deleted; revocation is checked on every
   request. Users are not hard-deleted.
3. Onboarding by invitation only: created by an owner or administrator for
   one e-mail address and one role, single use, 72 hours by default, shown
   once for manual delivery, only the token digest stored, nothing sent. An
   existing account must sign in to accept; an invitation never sets or
   resets an existing password.
4. Password change needs the current password, has a minimum of 12
   characters and no composition rules, is limited to five wrong attempts
   per five minutes, and ends every session of the user.
5. No e-mail, no password recovery, no administrator password reset.

Design decision (technical, same ADR): the runtime database role gets no
write access to `users` or `memberships`. Changes run in `SECURITY DEFINER`
functions that take the actor from the tenant context, lock the organization
row and re-check the actor before applying the rule; the last-owner rule is a
trigger. Alternative not taken: `UPDATE` grants with row level security and
the rules in Python only (a bug in one handler would then be a privilege
escalation, and concurrent last-owner changes would need the same lock
anyway). Following ADR-021, the downgrade of `0010` is refused while a
revoked membership or an invitation exists.

Open for the owner: the authority rule (1), invitation lifetime and whether
invitations must be bound to an address (3), the password policy (4).
Before remote access: attempt limits that survive a restart and cover the
invitation endpoints.

### ADR-024 — PROPOSED: reconciliation shows the provider operation identity

Session 2026-12-01-02 (F1-05), closing the gap noted in session
2026-11-30-01. The reservation list and the manual-resolution answer expose
`provider_operation_id`, `provider_identity_scheme` and the version of the
stored fingerprint to roles with `budget:read` (owner, admin). Legacy
reservations are labelled as such instead of being presented as unique. The
caller's `operation_key` and the fingerprint value stay internal. No schema
change; nothing calls a provider or derives a charge.

### ADR-025 — PROPOSED: provider interface and deterministic fake for F2-01 (specification only)

Session 2026-12-01-04. [docs/proposals/f2-01-ai-provider.md](docs/proposals/f2-01-ai-provider.md).
One `AIProvider` interface with `check_availability` and `execute`, typed
errors (`auth_required`, `rate_limited`, `provider_timeout`,
`invalid_output`, `provider_unavailable`, `cancelled`), usage that is `null`
with a reason where unknown and maps onto the existing `usage_events`
columns, a deterministic fake selected by the task input, and one synthetic
job kind. Nothing is implemented: F2-01 depends on F1-07 and F0-08, which
are open. Open questions are listed in the proposal. The fake says nothing
about real providers; Claude Code with official OAuth remains the chosen
integration for F2-02.

Update, session 2026-12-01-06: the proposal is now version 2. It keeps the
requested and the reported model as two separate optional fields
(`usage_events.requested_model`, new and nullable; `usage_events.model` for
the reported one), drops `ProviderCancelled` (a cancelled attempt is a
killed process), selects the provider through the task document, and adds an
implementation sequence with an expected migration `0012`. Still a proposal;
the gate is unchanged.

Update, session 2026-12-02-01: implemented offline (see ADR-026 and
[docs/providers.md](docs/providers.md)); awaiting review.

### ADR-026 — PROPOSED: offline F2-01 slice ahead of its gate; a provider's minimum wait is never shortened

Session 2026-12-02-01.

**Gate exception (owner instruction, 2026-12-02).** The offline
fake-provider slice of F2-01 may proceed while VS-01 is open. The exception
is narrow: synthetic inputs and the built-in fake provider only. It does not
open F2-02 or anything that touches a real provider, a CLI, a credential or
money; those keep their gates (F1-07, F0-08). VS-01 stays open.

**Retry rule (resolves the review note of 2026-12-01).** The local backoff
stays exponential and capped at 300 s. A minimum wait stated by a provider
is never shortened: the delay is the larger of the two, cap or no cap. If
that minimum exceeds 3600 s, or cannot be read, the retry sequence ends and
the job fails with the provider's code and `retry_terminated`. The platform
neither calls early nor holds a job for hours. Alternative rejected: capping
the provider's wait at the local cap (the version 2 proposal), which calls
earlier than the provider asked.

**Other decisions taken with the implementation, for review.**
- Job input is one validated JSON column (`jobs.input`), not a table per
  kind. A job without input hashes exactly as before, so existing
  idempotency keys keep working.
- One provider call per attempt, one usage row per attempt.
- The fake's simulated-outcome controls (`fake_*`) are part of the
  `structured_summary` input, accepted only while `GLOWLABS_AI_PROVIDER` is
  `fake`, and read only by the fake. The setting is unset by default.
- Usage a provider reported is kept even if the attempt is then cancelled.
- Requested and reported model are separate optional fields, both shown; no
  mismatch warning until routing exists (owner instruction).
- The offline slice uses the snapshot submission roles (owner instruction).
  Permissions and spending controls for real providers remain open.
- Browser tests can run next to a running application
  (`scripts\e2e.ps1 -Isolated`: own ports, build directory and run
  directory); extends ADR-017.

Not decided here: anything about real providers; the brief job kind
(proposed in [docs/examples/synthetic-brief-v1.md](docs/examples/synthetic-brief-v1.md));
the research slice (proposed in
[docs/proposals/f3-research-slice.md](docs/proposals/f3-research-slice.md)).

### ADR-027 — PROPOSED: offline Evidence → Brief as its own job kind; count metrics take Number only

Date: 2026-12-02 (session 03). Status: implemented, **awaiting independent
review**. Owner instruction for the scope: build the next offline slice,
with an explicit, versioned brief contract, on the offline provider only.

**Brief.**
- A new job kind `evidence_brief` with the result contract
  `evidence_brief.v1`; `structured_summary` is not extended. Migration
  `0013` only widens the allowed kinds.
- The caller names a goal. The server snapshots the goal into the job input
  and names the evidence set; the provider cannot change either. The stored
  result is composed by the platform from its own goal and evidence plus the
  validated provider answer.
- Validation is structural and referential: facts cite existing
  observations, hypotheses are labelled and cite existing facts, the
  evaluation's primary measure is the chosen goal and its source. This is
  how "engagement never stands in for bookings" is enforced, not by wording.
- Evidence is one synthetic set shipped in the package, the same for every
  brand, pinned by a test to the reviewed example. Alternative rejected:
  storing evidence per tenant now; that is the F3 data model and is not
  decided.
- The deterministic provider fills a fixed English template. It is labelled
  as synthetic and as not an AI wherever it is shown.
- Permissions are those of the offline slice (ADR-026). Nothing here decides
  permissions, budgets or routing for real providers.

**Simulated failures.** A provider's error is stored with the provider's
name. The web shows a fake provider's error as simulated and needing no
action; any other provider's error keeps its actionable message.

**Goal units.** Metrics that count things (reach, impressions, followers,
video views, profile visits, link clicks, leads, conversions) accept the
unit Number only; only a custom metric is unrestricted. Enforced by the
server's validation and published through `GET /goal-rules`. No database
constraint was added, because existing rows may not satisfy it; a goal
stored with another unit must be given a valid one when it is next changed.
Reversible: the rule is one table in `glowlabs/domain/goals.py`.
Open for the owner: whether any count metric should also accept Percent
(for example "followers, +10 %"); today that is a custom metric.

### ADR-028 — PROPOSED: offline conversation workflow; workflow, policy and transport kept apart

Date: 2026-12-05 (session 01). Status: implemented, **awaiting independent
review**. Owner instruction for the scope: one offline Instagram
conversation flow with synthetic events and a fake transport, reusing
ZernFlow where it works and OpenReply as a reference.

- **Three separate parts.** The flow interpreter returns what it wants done
  and does nothing itself. The policy gate is a pure function of the reply
  and stated facts. The transport is an interface with one fake
  implementation. `dispatch` is the only place where they meet, and it asks
  the gate first. Alternative rejected: ZernFlow's design, where each node
  calls the provider and the database while it runs; the fake could not be
  replaced without rewriting nodes.
- **One runner.** A run is a job of the existing queue (`conversation_flow`),
  one per stored event, with the event's id as idempotency key. Its outcome
  (lead, reply intent, handoff, audit rows) is committed in the same
  transaction as the job result. No second scheduler or session table.
- **One contact store**: `contacts`, unique per brand, platform and platform
  user; a lead is a contact in stage `lead`.
- **Idempotency in constraints.** An event is unique by event id and by
  comment id per organization; one intent per event and node; one handoff per
  event.
- **Simulation enforced by the schema.** Only `synthetic` events, `simulated`
  intents and the `fake` transport can be stored at revision `0014`.
- **Reuse.** ZernFlow `e33ed46` (MIT): flow shape, keyword matcher,
  condition operators and traversal rule ported to Python with the notice
  kept. OpenReply `553bd17` (MIT): reference only.
- **Open.** A denied reply still creates the lead and the handoff. Sending
  happens before commit, which is acceptable only for the fake: a live
  transport needs the intent committed first (docs/conversations.md). The
  policy limits are placeholders, not verified against Meta.

Reversible: additive migration with a guarded downgrade; the slice is not
referenced by any other feature.

### ADR-029 — PROPOSED: read-only Instagram connection through Meta's Unified Login; the token is encrypted and unreadable by the API's database role

Date: 2026-12-14. Status: PROPOSED, implemented against a stand-in for Meta,
awaiting independent review. Never run against Meta. Description and
remaining setup: [docs/instagram.md](docs/instagram.md).

- **Login product.** Unified Login (Facebook Login for Business with a
  configuration that has Instagram assets), as the owner found in the live
  Meta app. The older Instagram Login and the Page-based Facebook Login
  flows, scopes and token exchange are not implemented.
- **Read-only by construction.** The Meta boundary
  (`glowlabs/integrations/meta`) has no method that writes. Permissions
  asked of the owner: `instagram_basic`, optionally
  `instagram_manage_insights`. Publishing, comments, messaging and ads are
  separate packages with their own permissions and job kinds.
- **State.** Random, stored only as SHA-256, single-use, ten minutes, bound
  to the member, the organization and the brand. Its row is visible only to
  the member who created it (row-level security by user), so the callback
  can find it before it knows the organization, and nobody else can use it.
- **Credential.** AES-256-GCM with a key from the operator's configuration,
  bound to organization and brand. `glowlabs_app` has no `SELECT` on the
  token column; only the worker's role does. The worker decrypts and hands
  the token to the handler on standard input. Consequence: the API cannot
  upsert the row in one statement (`ON CONFLICT DO UPDATE` reads the
  column); it inserts, then updates.
- **Unavailable is not zero.** Every metric is a value Meta returned or
  `null` with a stated reason; the result contract and the worker enforce it.
- **Revoked access.** Meta's error 190 fails the job once, deletes the
  stored token and puts the connection in `reauthorization_required`.
- **Disconnect is local.** No revocation call is documented for this kind
  of token; the page tells the business where to remove the app at Meta.
- **Modes.** `GLOWLABS_META_MODE` unset (refuse), `mock` (built-in stand-in,
  labelled, invented data) or `live`. A connection made in one mode is never
  read through the other.
- **New dependency.** `cryptography` 46 (Apache-2.0 / BSD-3-Clause).
- **Open.** Eight points Meta's pages did not settle are listed in
  docs/instagram.md and must be observed in the first live test. No
  deauthorization or data-deletion callback yet. No HTTPS address exists
  for the callback: that is a separate decision about exposure.

Reversible: additive migration `0015` with a guarded downgrade; with the
mode unset the feature refuses to connect and nothing else depends on it.

### ADR-030 — PROPOSED: a client authorizes Instagram from a single-use link without a GlowLabs account; history is imported page by page with a time checkpoint

Date: 2026-12-15. Status: PROPOSED, implemented against a stand-in for Meta,
awaiting independent review. Never run against Meta.

Context: the agency operates the dashboard, but the Instagram account belongs
to the client, who has no GlowLabs account and should not need one. The quick
sync reads 25 posts; analysis needs the account's history.

Decision, client link:

1. A member with `instagram:connect` creates an invitation bound to one
   organization and one brand. Its secret is random, returned once, stored
   only as SHA-256, and carried in the address fragment.
2. It expires, can be revoked, and is used up by the first authorization that
   completes. A denial or a failure leaves it usable.
3. Each authorization started from it gets a fresh state: single-use, ten
   minutes, bound to the invitation and to the browser that started it
   (digest of an `HttpOnly` cookie). No member session is involved.
4. The callback address is shared with the member flow. The state decides the
   path. Lookups before the tenant is known go through three database
   functions that take a digest and return identifiers.
5. Possession of the link is the authority to connect an account to that
   brand. This is accepted, and bounded by expiry, single use and revocation.

Decision, history import:

6. A new job kind `instagram_history`. The handler streams pages; the worker
   stores each page, its counters and the checkpoint in one transaction
   guarded by the job's lease. One row per media id and connection.
7. The checkpoint is a date, not a cursor: Meta's documentation says cursors
   must not be stored. A new attempt or a resumed run starts at `until` =
   oldest stored date plus one second, and the overlap is deduplicated.
8. A run has an item limit and pauses when it reaches it. Rate limit, cancel,
   interruption and exhausted attempts all leave a resumable import. A token
   Meta rejects ends it and asks for a new authorization.
9. The quick sync updates media in place and no longer deletes stored media.
10. Coverage is stated, not implied: provider count against stored count, the
    oldest date reached, and every unavailable metric with its reason.

Alternatives rejected: giving the client a GlowLabs account (more to manage,
and a password for one click); a link that carries the state directly (no
fresh state per attempt, no browser binding); storing the provider's cursor
(documented as unreliable); one job per page (progress and cancellation
spread over many jobs).

Consequences: two public endpoints and two public pages exist and need a
request-rate limit before any exposure. A client link needs GlowLabs to be
reachable over HTTPS from the client's network, which is a separate decision.

Reversible: additive migration `0016` with a guarded downgrade.

### ADR-031 — PROPOSED: a client link cannot replace a connection without the agency; public link endpoints are rate-limited; one lock order

Date: 2026-12-15 (session 02). Status: PROPOSED, implemented against a
stand-in for Meta, awaiting independent review. Never run against Meta.
Amends point 5 of ADR-030.

Context: the independent review of commits `4353084` and `68ed317` found no
critical or high defect, and confirmed that whoever held a pending link could
replace a brand's connection and delete what had been read. It also found
two deadlock paths, an import that lost insights on a rate limit, and resume
edge cases. The owner asked for rate limits and explicit agency approval
before the endpoints are exposed.

Decision:

1. Through a link: a brand with no connection (or a disconnected one)
   connects at once. The account already connected is renewed at once and
   its data kept. Anything else is stored as a pending replacement and
   changes nothing until a member with `instagram:connect` approves it;
   rejecting deletes it. It expires (default 72 hours). At most one per
   brand.
2. The pending grant is encrypted like a connection's. The API's database
   role still cannot read a token: approval moves it inside the database
   through one function that checks the tenant and that the connection is
   still the one the request was made against.
3. Approval is refused while an import is active. Changing the account, by
   any path, stops the old account's running reads.
4. A member's own authorization stays immediate; it revokes the brand's
   pending links and discards a pending replacement.
5. The public endpoints (`inspect`, `start`, `result`, callback) are limited
   per client address and in total per endpoint, in the memory of the single
   backend process; `start` also per link, in the database. The client
   address comes from `X-Forwarded-For` only as far as
   `GLOWLABS_TRUSTED_PROXY_HOPS` says; default 0.
6. Every path takes locks in one order: brand, links, states, jobs,
   connection, pending replacement, imports and media.
7. An import resume skips, by id, the media already stored at the checkpoint
   second and does not count them again. A rate-limited insights call fails
   the page instead of storing it without numbers. A refused token is
   deleted only if it is still the stored one.

Alternatives not taken: approval at link creation (the agency would approve
before knowing which account arrives); requiring a disconnect first (leaves
the brand without data while the client acts); approval also for the same
account (no change of whose data is read; it would only slow renewal); a
shared rate-limit store (one process on one server today).

Consequences: schema head `0017`. The limiter resets on restart and must be
replaced if the backend ever runs as several processes. Same-account renewal
without approval is a judgement of this session; the owner can ask for
approval there too.
