# Plan técnico de implementación — GlowLabs

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

## Revisión posterior a la presentación

El propietario propone PC Windows como servidor inicial y socia mediante navegador. Véase ADR-008 en DECISIONS.md. Recomendación: priorizar instalación Windows y pruebas de cliente Safari/Chrome, aplazando instalación completa Mac; mantener portabilidad Linux. Las puertas Mac-local de este plan corresponden a la propuesta inicial y requieren ajustarse al cerrar esta revisión, no son necesarias para demostrar acceso web. Acceso remoto seguro pasa a ser requisito del piloto compartido; sin desplegar ni exponer servicios todavía. Claude Code OAuth elegido; Apify 20 USD/mes tentativos. Docker Desktop localizado en Inicio, motor pendiente.


Fecha: 2026-11-25 (Europe/Madrid). Estado: propuesta técnica para revisión, sin implementación iniciada.
Fuente de verdad: AGENTS.md, MASTER_SPEC.md, ARCHITECTURE.md, ROADMAP.md, DECISIONS.md y START_HERE.md, leídos íntegramente. Este documento concreta esos requisitos; no amplía el MVP.

## 1. Estado y objetivo inmediato

El propietario confirma en esta sesión que la socia aprobó todo el alcance. Su skill de edición sigue pendiente. Ambos usan Claude con un plan declarado de 100 USD; nombre contractual, modalidad y cuenta/plan ChatGPT pendientes de identificar. No se deduce permiso de uso compartido del precio de una suscripción.

El workspace contiene el handoff documental, sin aplicación, manifiestos, tests ni repositorio Git. Inventario y evidencias en ENVIRONMENT_AND_RESEARCH.md. La primera entrega de código propuesta será VS-01: **usuario → organización/marca → job determinista → resultado persistente → auditoría y coste**. No requiere skill creativa, scraping, publicación ni consumo de IA. Primero se presentan este plan y sus decisiones al propietario.

No se fija una fecha global ni un rendimiento prometido. Tras VS-01 y los benchmarks de IA/vídeo se estima el trabajo restante usando resultados reales.

## 2. Arquitectura propuesta

Monolito modular con Next.js/TypeScript para interfaz, FastAPI/Python para reglas de negocio, PostgreSQL/pgvector para persistencia y workers con cola en PostgreSQL. Un único backend aplica autorización; Next.js no duplica reglas de negocio. OpenAPI/JSON Schema versionados y cliente TypeScript generado evitan contratos divergentes. SQLAlchemy + Alembic para transacciones y migraciones. No Redis, Kafka, Kubernetes ni framework de agentes adicional inicialmente.

En desarrollo local: web/API y worker host; PostgreSQL/pgvector mediante Compose. Solo loopback, puertos configurables y apertura local cuando se autorice el arranque. En Linux futuro: web/API/worker en servicios separados, DB y almacenamiento intercambiables. Los CLI siguen vinculados al host y principal autenticado permitido, sin copiar sesiones a contenedores. Un proceso worker persistente consume jobs; las sesiones de agentes se crean y terminan por tarea.

Estructura objetivo (todavía no creada):

```text
apps/web/                  # interfaz y cliente API generado
services/api/              # auth, tenants, marcas, contenido, costes
services/worker/           # runner, adaptadores CLI, multimedia
packages/contracts/        # esquemas versionados y fixtures
skills/                    # manifiestos y recursos revisados por versión
infra/compose/             # DB, healthchecks y perfiles locales
scripts/                   # wrappers .ps1 y .sh sobre lógica portable
tests/                     # contratos, aislamiento, E2E y portabilidad
docs/sessions/             # handoffs por sesión
docs/evidence/             # resultados sanitizados por SO/version
```

### Aislamiento y autenticación

- `organization_id` obligatorio en tablas privadas. Relaciones por claves compuestas `(organization_id, id)` para impedir referencias entre tenants. `brand_id` debe pertenecer a la misma organización.
- Contexto de tenant derivado de sesión y membership verificada, nunca confiando solo en un header. RLS con rol de aplicación sin BYPASSRLS ni privilegios de propietario; contexto transaccional y limpieza del pool. Migraciones con rol separado. Casos sin contexto denegados.
- RBAC propuesto: owner/admin, editor, reviewer y viewer. Matriz explícita de lectura, edición, aprobación, publicación, costes y secretos. El worker revalida permisos/estado antes de efectos externos.
- Sesiones opacas revocables en cookie HttpOnly, SameSite y Secure en HTTPS; contraseñas con biblioteca mantenida/Argon2id, CSRF, límites de intentos y sin auto-registro público inicial. Selección exacta de librería en F0-04; no construir criptografía propia.
- Workers registrados con identidad revocable y capacidades; reciben solo el contexto de la tarea. Un directorio temporal por job no constituye por sí solo una barrera de seguridad: exigir permisos de SO, herramientas permitidas y aislamiento verificable antes de usar datos privados.
- Storage por tenant/asset ID validado, originales inmutables y checksums; prevenir traversal, symlinks y descarga por ID ajeno. URLs de acceso expiran y requieren autorización.

### Jobs, skills y selección de modelos

Workflow determinista y DAG acotado: pasos con inputs/outputs tipados, dependencias y checkpoints. Estados de ejecución separados del estado editorial. Claims transaccionales, leases, heartbeat y fencing token impiden que un worker antiguo confirme resultados después de perder el lease. Entrega al menos una vez con efectos idempotentes; no prometer exactly-once externo.

Cada skill declara versión/hash, schemas de entrada/salida, modalidad, herramientas permitidas, límites, validadores y conjunto de evaluación. Ninguna fuente externa puede elevar permisos ni instalar herramientas. Se cargan solo las skills pertinentes. No se heredan indiscriminadamente hooks, plugins o memoria personal del CLI.

El router usa primero requisitos de capacidad y calidad, después latencia y coste por resultado aprobado. `economy/balanced/premium` serán políticas, no nombres de modelos fijos. Catálogo explícito con evidencia, fecha y procedencia; no inventar un endpoint de listado de modelos. Modelo solicitado y modelo reportado se registran por separado. Escalado limitado, sin bucles de autocorrección ilimitados. Inicialmente concurrencia conservadora, ampliada solo tras medir memoria, límites del plan y latencia.

Una invocación nueva por tarea es el default. Reanudar solo con tenant, usuario, inputs y versión compatibles. Codex/Claude son adaptadores sustituibles; ejecutan mediante sus interfaces oficiales, sin extracción de tokens. No se asume que recibir imágenes implique comprender vídeo o audio de forma nativa. Un benchmark decidirá qué combinación de frames, transcripción y modelo sirve para cada tarea.

### Memoria persistente

PostgreSQL conserva entradas originales, evidencias, versiones y relaciones. La recuperación combina IDs/fechas, full-text y semántica con filtros de autorización dentro de cada consulta. pgvector no genera embeddings: falta seleccionar y evaluar un modelo local con licencia, idiomas y recursos adecuados. Full-text permite arrancar, pero no cierra la aceptación de memoria híbrida.

El context builder entrega un manifest con IDs/versiones/scope, motivo de inclusión, tamaño y omisiones. Reglas activas compactas, historial accesible y resúmenes enlazados a fuentes. Un conflicto de preferencias se resuelve por alcance, vigencia y aprobación, o se presenta a revisión. Feedback puntual nunca se convierte automáticamente en regla global. Borrado/retención debe propagarse a embeddings, cachés, archivos temporales y futuras restauraciones mediante procedimiento documentado.

### Economía y observabilidad

Cada job produce audit/usage events append-only correlacionados por tenant, marca, contenido, ejecución y paso. Se distinguen uso observado, estimación y asignación contable. Tokens no reportados quedan `null` con razón; no se simula una factura por token de una suscripción.

Vistas separadas: gasto facturado, coste atribuido y proyección equivalente API. Suscripciones y research compartido se asignan con política versionada cuya suma no exceda el total original. Ajustes mediante eventos compensatorios. Presupuestos reservados atómicamente antes de ejecutar y liquidados al acabar/fallar; límites de tiempo, reintentos y recursos cuando el coste exacto no está disponible. No garantizar un tope monetario exacto si el proveedor no ofrece corte fiable.

Medir render, almacenamiento, CPU/GPU cuando observable, duración, reintentos y revisión humana. No afirmar GPU-seconds sin medición. Trazas/logs sanitizados con IDs; payloads privados en storage autorizado, no en logs globales. Métricas de calidad: aceptación, número de revisiones, fidelidad a marca, defectos críticos y coste por Reel aprobado. División por cero produce “sin aprobados”, no coste cero.

### Vídeo, aprobación y publicación

La IA propone un EDL; un intérprete determinista valida y ejecuta operaciones permitidas. Contrato creativo definitivo y motor de edición bloqueados hasta revisar la skill de la socia. El trabajo previo puede definir assets, jobs, límites y formato del sobre, sin inventar sus reglas.

CPU como referencia; NVENC/VideoToolbox opcionales. Comparar duración, resolución, subtítulos, sincronía y percepción, no hashes binarios entre encoders. Originales inmutables, versiones y caché por segmento/inputs/perfil; re-render parcial solo si las dependencias de transición/audio lo permiten, con render completo como fallback.

Aprobación vinculada al hash de vídeo + caption + cuenta destino + configuración editorial relevante. Una nueva versión invalida aprobación aplicable. Publicación con outbox, estado de reconciliación y comprobación de aprobación justo antes de enviar. Si Meta puede haber aceptado una petición cuyo resultado se perdió, no reenviar a ciegas.

## 3. Fases y puertas de aceptación

Las subtareas, dependencias, pruebas y estados están en BACKLOG.md. Todo avance de fase requiere demo, evidencias y handoff, no solo código compilado.

| Fase | Entrega | Puerta de salida |
| --- | --- | --- |
| 0. Descubrimiento | Inventario, decisiones, contratos preliminares, threat model, matriz de plataforma y plan | Alcance confirmado; stack/contratos revisables; bloqueos y licencias visibles; ruta de instalación Windows/Mac definida |
| 1. Fundaciones | VS-01, auth/tenants/marcas, jobs, storage, ledger, backup | Dos tenants aislados; cancelación y recuperación tras caída; instalación y restore reales Windows/Mac; CI portable |
| 2. IA, memoria y costes | VS-02: brief estructurado con contexto y trazabilidad | Adaptadores permitidos probados por host, JSON validado, recuperación histórica sin fugas, presupuestos concurrentes y costes reconciliables |
| 3. Research y planificación | VS-03: evidencia → oportunidad → guion/calendario | Fuentes autorizadas, dedup, cache por scope, hipótesis diferenciadas y QA humano con coste |
| 4. Edición y revisión | VS-04: material propio → vídeo → corrección → aprobación | Skill revisada; ambos modos; CPU Windows/Mac; Safari real; versiones y aprobación exacta |
| 5. Meta y analytics | VS-05: aprobado → publicado → métricas | Cuenta de prueba autorizada, permisos reales, no duplicados tras timeout, métricas ausentes explícitas |
| 6. Piloto | Instalaciones usables por propietario/socia y operación observada | Restore cruzado, errores recuperables, retención/seguridad revisadas, calidad y coste con material representativo |
| 7. Futuro | Migración central Linux y capacidad SaaS | Solo tras decisión independiente; no billing ni despliegue SaaS durante MVP |

Camino principal: F0 → F1 → F2 → F3 → F4 → F5 → F6. Auditoría de skill y preparación de permisos Meta pueden adelantarse tras autorización para reducir esperas; no bloquean VS-01. El cierre de F1 sí depende de pruebas Mac. El contrato de edición depende de la skill, no de una estimación nuestra.

## 4. Primer vertical slice: VS-01

1. Crear repositorio local no destructivamente cuando se inicie implementación; registrar baseline documental y reglas de secretos. Fijar runtimes y locks después de resolver dependencias en entornos limpios.
2. Preparar `doctor/bootstrap/start/stop` PowerShell y POSIX, Compose y migración inicial. Diagnóstico sin iniciar servicios por defecto; arranque local explícito.
3. Login y dos organizaciones de prueba; crear marca y objetivo desde navegador con permisos verificados.
4. Solicitar job `brand_snapshot`, sin IA: validar datos y generar un JSON determinista con versión y hash. No crear una falsa generación creativa.
5. Mostrar progreso, cancelación, resultado y eventos de auditoría/uso; conservarlo tras reinicio. La duración es observada; coste no medido queda desconocido.
6. Inyectar fallo de worker y lease vencido; demostrar reejecución segura y rechazo de confirmación obsoleta. Exportar y restaurar en instancia limpia.

Aceptación: usuario A no puede leer/escribir jobs, marcas, assets ni costes de B cambiando URL, body o headers; tampoco vía SQL con rol de aplicación. Doble submit crea un único efecto. Reinicio no pierde tareas. Tests pasan en las plataformas indicadas y los casos no ejecutados siguen pendientes. La demo incluye evidencia Windows y Mac antes de declarar VS-01 multiplataforma completo.

## 5. Matriz obligatoria de pruebas

| Superficie | Windows 11 x64 | macOS ARM64 | macOS Intel x64 | Linux x64/ARM64 |
| --- | --- | --- | --- | --- |
| Runtimes y doctor | Inventario realizado, instalación pendiente | Pendiente de equipo | Pendiente de equipo/runner | CI/build pendiente |
| Unitarias y contratos | CI + host | CI + host | CI/host específico | CI ambas arquitecturas según disponibilidad |
| Compose, RLS, migraciones, restore | Host real, motor Docker pendiente | Host real | Host real si se declara soportado | Integración DB y smoke antes de despliegue |
| CLI login/JSON/cancelación | Codex login detectado; Claude sin login | Cuenta propia, prueba pendiente | Cuenta propia, prueba pendiente | Adaptador futuro sujeto a términos |
| Multimedia CPU | Encoder detectado, render no probado | Render y fuentes pendientes | Render y rendimiento pendientes | Build/render pendiente |
| Interfaz y vídeo | Chrome real | Safari y Chrome reales | Safari y Chrome si equipo disponible | E2E navegadores soportados |
| Export/restore | Windows → Mac | Mac → Windows | Restore en arquitectura x64 | Restore de muestra antes de producción |

Playwright WebKit ayuda en CI, pero no sustituye Safari real. Los runners macOS alojados no implican Docker disponible: usar runners adecuados o pruebas locales para esa capa. No exigir CUDA, WSL o Rosetta. Docker en Windows puede usar Hyper-V si está disponible; falta verificar virtualización sin elevar permisos ni activar componentes ahora.

“Cualquier Mac” se traduce en diseñar para Intel/Apple Silicon y detectar requisitos; no en prometer hardware obsoleto o macOS sin soporte. Se fijará el mínimo conjunto de macOS requerido por Docker, CLI y dependencias seleccionadas. Instalar y abrir una web no acredita ejecución local completa.

## 6. Riesgos y decisiones de entrada

| ID | Bloqueo/decisión | Impacto y salida |
| --- | --- | --- |
| B01 | Docker no detectado | Bloquea integración DB; elegir backend/licencia e instalar después de revisar plan |
| B02 | Mac sin identificar ni acceso | Bloquea certificación multiplataforma; doctor y evidencia real Intel/ARM64 según cobertura disponible |
| B03 | Skill pendiente | Bloquea contrato creativo definitivo y F4; recibirla y revisar derechos, reglas, herramientas y ejemplos |
| B04 | Claude no autenticado; planes y uso compartido incompletos | Bloquea adapter real Claude; login oficial por usuario, confirmar términos aplicables y benchmark |
| B05 | Embeddings/modelos multimodales sin evaluar | Bloquea cierre F2/research audiovisual; seleccionar por calidad/licencia/hardware |
| B06 | Apify sin Actor/permiso/presupuesto fijados | Bloquea scraping real; pruebas con fixtures permitidas |
| B07 | Meta sin app/permisos/cuenta de prueba | Bloquea publicación real; contrato simulado no acredita integración |
| B08 | Auth/secretos/retención/acceso remoto pendientes | Resolver auth local en F0; acceso remoto y egress privado solo con autorización específica |

Recomendación para revisar: aceptar el stack propuesto y empezar VS-01 tras resolver Docker; mantener desarrollo local por persona, FFmpeg como base a evaluar, Remotion opcional y Metricool como baseline. No cambiar a API keys de IA ni contratar servicios para sortear bloqueos sin decisión del propietario.

## 7. Trabajo entre sesiones y agentes

SESSION_PROTOCOL.md define la coordinación. BACKLOG.md es la cola de trabajo; DECISIONS.md conserva ADRs; docs/sessions contiene lo realizado. Ningún chat sustituye al repositorio. Contratos y migraciones tienen un integrador único; tareas independientes pueden delegarse en worktrees cuando haya repositorio y autorización aplicable. Revisiones y pruebas preceden la integración. Esta sesión no ha creado agentes ni chats adicionales.
