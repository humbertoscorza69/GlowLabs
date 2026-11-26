# Backlog ejecutable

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
| F0-04 TODO | Resolver stack; auditar librerías auth/secretos, licencias transitivas, releases y avisos de seguridad; fijar locks/digests | Revisión plan | Matriz exacta instalada en entornos limpios; SBOM/avisos; ninguna dependencia flotante de producción |
| F0-05 BLOCKED | Elegir backend Docker Windows; identificar Mac; comprobar imágenes ARM64/AMD64 | B01/B02 | Docker/Compose + extensión vector operativos en ambos; manifiestos registrados; sin emulación obligatoria |
| F0-06 TODO | Cerrar RBAC, amenazas, política de retención y salida de datos; elegir almacén de secretos por SO | F0-03 | Revisión de escenarios de fuga/SSRF/injection; flujo revocación/restore; sin claves en repositorio |
| F0-07 BLOCKED | Recibir skill de socia; inventariar reglas, herramientas, ejemplos y derechos; construir rúbrica | B03 | Revisión con socia, casos de prueba autorizados y criterios creativos explícitos |
| F0-08 BLOCKED | Precisar planes IA y principal de ejecución; términos uso local/compartido y límites | B04 | Matriz permitido/pendiente por proveedor y topología; no deducir autorización contractual del login |
| F1-01 TODO | Repo local y scaffold; Python aislado, pnpm/uv locks; scripts doctor/bootstrap/start/stop y CI | F0-03/F0-04 | Instalación limpia y paths Unicode/espacios Windows/Mac; test Linux de lógica portable; secretos ignorados |
| F1-02 TODO | Compose DB, schemas, Alembic, roles DB, RLS y fixtures dos tenants | F1-01/F0-05 | Migración desde vacío y desde versión anterior; rol app no evade RLS; FKs cruzadas rechazadas |
| F1-03 TODO | Login/sesiones/RBAC; organización, marca y objetivo con UI/API | F1-02/F0-06 | E2E login, logout/revocación, CSRF y permisos negativos en lectura/escritura |
| F1-04 TODO | Cola DB; claim/lease/fencing, heartbeat, cancelación, reintento acotado y dead-letter | F1-02 | Dos workers compiten sin doble efecto; matar worker, recuperar lease, rechazar resultado obsoleto; cancelar árbol de procesos |
| F1-05 TODO | Ledger básico, auditoría, reservas y vista de job/resultado | F1-03/F1-04 | Eventos únicos, acceso tenant, null explícito; cancelación libera reservas; concurrencia no sobreasigna presupuesto |
| F1-06 TODO | Asset store local; manifest/hash, upload con límites; export/restore sin secretos | F1-02/F1-03 | Traversal y symlink denegados; originales intactos; restaurar DB+assets consistente; detectar checksum corrupto |
| F1-07 TODO | Integrar demo VS-01 y matriz de instalación | F1-03..06 | Snapshot determinista end-to-end; evidencia Windows/Mac; instalación desde cero y restore cruzado |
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
