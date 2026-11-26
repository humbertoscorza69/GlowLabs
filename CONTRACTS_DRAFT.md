# Contratos y modelo de datos preliminares

2026-11-25. Propuesta para revisión; sin schemas ejecutables ni migraciones. No fija el contrato definitivo de edición antes de la skill.

## Convenciones

IDs opacos, timestamps UTC y zona IANA para calendarios, dinero decimal con moneda, duración entera en ms, versiones explícitas. JSON Schema versionado; OpenAPI como contrato HTTP. `null` + razón para dato desconocido, no cero. Error común: `code`, `message`, `retryable`, `correlation_id`, `details` sanitizados. Paginación estable; optimistic concurrency por versión/ETag para ediciones y aprobaciones. Idempotency-Key acotada a tenant, actor y operación; mismo key con payload distinto produce conflicto.

## Modelo lógico

```mermaid
erDiagram
  users ||--o{ memberships : belongs
  organizations ||--o{ memberships : grants
  organizations ||--o{ brands : owns
  brands ||--o{ goals : measures
  brands ||--o{ assets : owns
  brands ||--o{ content_items : plans
  content_items ||--o{ edit_versions : versions
  edit_versions ||--o{ approvals : reviews
  content_items ||--o{ publications : publishes
  organizations ||--o{ jobs : runs
  jobs ||--o{ job_steps : contains
  job_steps ||--o{ usage_events : measures
  organizations ||--o{ memory_entries : remembers
  memory_entries ||--o{ embeddings : indexes
```

Todas las entidades privadas incluyen organización; incluso approvals/usage/embeddings que ya tienen padre. FKs compuestas evitan cambiar tenant al enlazar. `users` globales mínimos; membership concede acceso a organización. Las tablas globales públicas contienen exclusivamente material cuya reutilización se haya autorizado; los vínculos a clientes y anotaciones privadas permanecen separados. `UNIQUE(organization_id, idempotency_key, operation)` según contrato; índices de tenant+estado+fecha para jobs/ledger/memoria. `social_accounts`, `feedback`, `schedules`, `metric_snapshots`, `budgets`, `rate_cards`, `allocations`, `audit_events` se añaden en el slice propietario, no todas en una migración inicial gigante.

## Interfaces

| Contrato | Entrada/salida mínima e invariantes |
| --- | --- |
| API VS-01 | Crear sesión; listar membresías; CRUD marcas/objetivos; POST jobs; GET job/result/events; POST cancel; GET costes. Auth+tenant verificado en cada operación; sin endpoints de shell |
| JobRequest v1 | kind, schema_version, organization_id verificado, brand_id, actor_id, input_ref/hash, idempotency_key, deadline, priority, budget_ref. Job nunca acepta instrucciones arbitrarias como tipo de operación |
| JobResult v1 | job_id, attempt, fencing_token, output_ref/hash, validator_version, status, usage_event_ids, error. Commit atómico de resultado y eventos finales |
| SkillManifest v1 | id, version/hash, input/output_schema, capabilities, allowed_tools, model_requirements, context_policy, limits, validators, evaluation_set, license/source |
| AIProvider | checkAvailability → installed/version/auth/capabilities + evidencia; authGuidance → pasos oficiales; listModels → catálogo verificado o unavailable; executeTask → eventos/result; cancelTask → estado; usageReport → campos conocidos/null y fuente |
| ProviderTask v1 | principal_ref no secreto, job/tenant, skill_hash, model solicitado, context_manifest_ref, input/output_schema, tool allowlist, deadline y límites. Ningún contenido de otro tenant |
| MemoryEntry v1 | kind, scope, source_ids, observed_at, valid_from/until, version, status, confidence, approver, supersedes, content_ref/hash. Scope global requiere aprobación explícita |
| ContextManifest v1 | query/task, organization/brand/actor, selected entry IDs+versions, policy_version, sizes/estimates, omissions/conflicts y evidence links. Reproducibilidad sin exigir razonamiento privado |
| UsageEvent v1 | event/idempotency IDs, tenant/client/reel/job/step/attempt, provider/model/skill versions, observed usage nullable, duration/resources, source, rate_card, cost_kind actual/estimated/allocated, currency, amount, timestamp |
| BudgetReservation v1 | tenant, job, category, reserved_amount/units, status, expiration, settled_event_refs. Operación atómica y recuperación de reserva tras crash |
| Storage | putImmutable, readAuthorized, stat/hash, listScoped, exportManifest, restoreVerified, deleteByPolicy. No paths arbitrarios del usuario |
| EditEnvelope provisional | schema_version, assets IDs+hashes, profile/skill version, operation list, render settings, source evidence. Semántica de operaciones pendiente de skill |
| Approval v1 | tenant, reviewer, target_version, video_hash, publication_payload_hash, destination_account, decision, timestamp, revocation. Revalidación transaccional al publicar |
| Publication v1 | tenant/account, approval_id, scheduled_at+timezone, payload_hash, provider_container/media IDs, attempt, state, last_reconciliation. Incertidumbre no provoca reenvío automático |

## Estados y consistencia

Jobs: queued → running → succeeded/failed/cancelled; running → retry_wait → queued; cancel_requested hasta detener trabajo; agotamiento de reintentos → dead_letter. Espera de aprobación editorial no consume proceso de agente. Reintentos solo de errores recuperables; deadline/presupuesto persisten entre intentos. Terminar procesos hijos se prueba en Windows y POSIX.

Contenido: draft → in_review → approved/rejected → nueva versión si cambia. Publicación: scheduled → submitting → processing → published o failed; timeout ambiguo → reconciliation_required. Estados editoriales y de ejecución se relacionan por IDs, no se mezclan.

## Amenazas y controles a validar

| Amenaza | Control y prueba de aceptación |
| --- | --- |
| IDOR/fuga tenant | RLS + RBAC + FKs; atacante cambia IDs en UI/API/worker; accesos denegados |
| Fuga en retrieval/cache | Filtrado dentro de consultas y keys con scope; corpus adversarial devuelve cero entradas privadas ajenas |
| Inyección desde research/asset | Contenido externo marcado como datos; sin herramientas de publicación/secretos en agente creativo; fixture malicioso no amplía permisos |
| SSRF/traversal | Fetcher con esquema/host/IP permitidos, valida redirects y DNS; IDs de assets; bloquea loopback/red privada/metadata y escapes de path |
| Worker comprometido | Principal mínimo, sandbox probado, secretos fuera del contexto, workspace limitado; no acceso al home personal ni otros tenants |
| Ejecución duplicada/stale | Lease/fencing/idempotencia/outbox; prueba kill/restart y timeout externo ambiguo |
| Aprobación obsoleta | Hash/versión/cuenta revalidados; cambiar caption o vídeo bloquea publicación previa |
| Coste fuera de control | Reservas, concurrencia, deadlines y kill de hijos; límites del proveedor cuando disponibles, límites estimados identificados |
| Fuga en backup/logs | Sanitización y export sin secretos; test de artefactos y restauración con reautorización |
| Pérdida de datos/borrado | Snapshot consistente DB+assets, checksums, restore ensayado, retención documentada y registro de borrados a reaplicar |

Pendiente antes de código: schemas formales y fixtures, matriz RBAC definitiva, política de retención, almacén de secretos y aislamiento de procesos por SO. Revisión de seguridad antes de habilitar datos privados o acceso remoto.
