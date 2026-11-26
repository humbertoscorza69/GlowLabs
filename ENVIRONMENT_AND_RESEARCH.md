# Inventario e investigación de dependencias
## Corrección de inventario y datos del propietario

Segunda inspección 2026-11-25: `Get-StartApps` devuelve Docker Desktop, AppID `Docker.DockerForWindows.Settings`; el propietario confirma que lo tiene instalado. El comando sigue sin aparecer en PATH y no se observan procesos/servicios Docker con las consultas realizadas. No concluir “no instalado”: localizar instalación y verificar motor/Compose. El propietario declara Apify disponible, presupuesto tentativo 20 USD/mes; no se consultaron cuenta ni saldo. Claude Code OAuth elegido para integración; estado de login real no se ha modificado.


Inspección: 2026-11-25. Evidencia local y consulta de fuentes oficiales; no equivale a integración probada. No se instalaron paquetes, ejecutaron inferencias, publicaron contenidos, abrieron servicios ni inspeccionaron almacenes de tokens. Consultas públicas sin datos privados del proyecto.

## Entorno observado

| Componente | Resultado |
| --- | --- |
| Workspace | Inicialmente solo AGENTS, START_HERE, MASTER_SPEC, ARCHITECTURE, ROADMAP y DECISIONS; sin código ni skill de socia |
| Git | 2.53.0.windows.2; `git status --short` devuelve que no es repositorio; no se inicializó |
| SO | Windows 11 Pro x64, 10.0.26200 |
| CPU/RAM | Ryzen 9 9900X; 33.156.329.472 bytes de RAM (~30,9 GiB) |
| Disco C | Aproximadamente 320 GiB libres en la inspección; variable |
| GPU | NVIDIA GeForce RTX 5060 y AMD Radeon integrada; no benchmark ni VRAM verificada |
| Node/npm/pnpm | 24.14.1 / 11.11.0 / 12.8.1 |
| Python | `python` resuelve al venv de Hermes, versión 3.11.9; no reutilizar para GlowLabs |
| Python Launcher | Enumera 3.14, 3.12 y 3.11; `py -3.12 --version`: 3.12.10 |
| uv | 0.11.23 |
| Rust/cargo | 1.94.1 / 1.94.1; no son dependencia directa propuesta del MVP |
| Docker/Compose | No comando en PATH; rutas habituales global/per-user ausentes. Motor no verificado; no afirmar ausencia absoluta en todo el disco |
| Virtualización | Consulta de feature Hyper-V requiere elevación; no se elevó ni activó nada |
| PostgreSQL | `psql` no encontrado en PATH; no servidor comprobado |
| FFmpeg/ffprobe | Ejecutables disponibles; FFmpeg 8.1.1 full build Gyan con `--enable-gpl --enable-version3`; libx264, AAC y NVENC listados |
| Codex | CLI 0.153.4; `codex login status`: autenticado con ChatGPT; modelo/plan/quotas y ejecución no comprobados |
| Claude Code | 2.1.267; `claude auth status --json`: loggedIn=false, authMethod=none, subscriptionType=null |
| Mac/Linux | Sin acceso ni ejecución de pruebas; modelos y versiones Mac desconocidos |

El estado local del CLI Claude no contradice que el propietario use Claude en otra superficie. Debe autenticarse este CLI mediante su flujo oficial cuando corresponda. No se han modificado credenciales.

## Candidatos de versión y licencia

Son versiones observadas, no un lock validado. Antes de integrar: resolver versiones exactas, peer dependencies y wheels por arquitectura; revisar avisos de seguridad, licencias transitivas e imágenes por digest. Evitar `latest` en manifests/Compose finales.

| Dependencia | Evidencia y propuesta | Pendiente |
| --- | --- | --- |
| Next.js | Registro npm: 16.4.6, Node >=20.9, MIT; Node 24 local satisface ese requisito | React/TypeScript compatibles, build y advisories; fijar toolchain |
| FastAPI | PyPI: 0.165.0, Python >=3.11, MIT | venv propio; probar Python 3.12 como baseline conservadora |
| SQLAlchemy / Alembic | PyPI: 2.1.9 / 1.20.1; MIT | Validar combinación y migraciones con PostgreSQL elegido |
| Psycopg | PyPI: 3.3.9, Python >=3.10, LGPL-3.0-only según metadata | Wheels ARM64/x64 y obligaciones del paquete/binary transitivo |
| PostgreSQL / pgvector | Proponer PostgreSQL 17 como baseline a evaluar; pgvector documenta v0.8.7 y PostgreSQL 13+; LICENSE con términos PostgreSQL | Patch mantenido/digest, multiarch y restore real; no imagen validada aún |
| Docker Desktop/Compose | Documentación contempla Hyper-V además de WSL2 en Windows; licencia condicionada a uso/organización | Elegibilidad, instalación y backend; requisitos Mac actuales |
| FFmpeg | Binario local GPL/version3; licencia depende de build/componentes | No describir este binario como LGPL simple; decidir distribución y codecs, notices y revisión de patentes si procede |
| Whisper | Repositorio oficial con licencia MIT; candidato local de transcripción | Versión/weights/runtime, CPU, calidad español y wheels; no descargar aún |
| PySceneDetect | Documentación 0.7.3; repo BSD-3-Clause | Runtime y dependencia de vídeo, benchmark adaptativo CPU |
| Remotion | Licencia propia; página consultada diferencia elegibilidad gratuita y planes de empresa | Opcional, no dependencia base ni compra; comprobar elegibilidad del uso automático y empresa |
| Auto-Editor | Solo alternativa opcional del handoff | No evaluado ni seleccionado; versión/licencia/beneficio antes de incorporarlo |
| Embeddings | Ningún modelo seleccionado | Licencia de código y pesos, español, memoria CPU, dimensión, calidad y migración de índice |
| Auth/secretos/tests | Bibliotecas mantenidas, almacén SO, pytest y Playwright como candidatos | Versiones/licencias y prueba antes de lock; no inventario de paquetes instalados |

Fuentes de versiones: [Next npm](https://registry.npmjs.org/next/latest), [FastAPI PyPI](https://pypi.org/pypi/fastapi/json), [SQLAlchemy PyPI](https://pypi.org/pypi/sqlalchemy/json), [Alembic PyPI](https://pypi.org/pypi/alembic/json), [Psycopg PyPI](https://pypi.org/pypi/psycopg/json). Metadata consultada mediante HTTP público; no se instaló código.

Fuentes técnicas/licencias: [Next instalación](https://nextjs.org/docs/app/getting-started/installation), [pgvector](https://github.com/pgvector/pgvector), [pgvector LICENSE v0.8.7](https://github.com/pgvector/pgvector/blob/v0.8.7/LICENSE), [Docker Windows](https://docs.docker.com/desktop/setup/install/windows-install/), [FFmpeg legal](https://ffmpeg.org/legal.html), [Whisper](https://github.com/openai/whisper), [PySceneDetect docs](https://www.scenedetect.com/docs/latest/), [PySceneDetect repo](https://github.com/Breakthrough/PySceneDetect), [Remotion licencia](https://www.remotion.dev/docs/license/pricing).

## IA oficial: qué se ha comprobado

**Codex:** ayuda local confirma `exec`, `--json`, `--output-schema`, `--ephemeral`, `--model` y opciones de sandbox. Documentación oficial describe ejecución no interactiva y autenticación ChatGPT. Hay capacidad documentada de automatización; aún falta validar salida, consumo, cancelación y modelo en estos hosts. El login local no acredita cuotas ni habilita compartir una cuenta. No se leerá auth.json ni se adaptarán tokens internos.

**Claude Code:** documentación oficial describe `-p` y salida estructurada. El proceso debe comprobar formato y estado de resultado, además del exit code. La página legal distingue contratos y condiciones para incluir Claude Code en productos/servicios; contempla autenticación propia por usuario final y prohíbe intermediar consumo en su nombre en las condiciones descritas. Por tanto, la topología compartida necesita revisión del contrato aplicable, no una inferencia desde el precio del plan. El binario local está instalado, sin login detectado.

No se asume que un SDK de agente tenga los mismos permisos de autenticación que la ejecución del CLI. El MVP sigue proponiendo CLI oficial con adaptador. Descubrimiento de modelos/capacidades se basará en interfaces documentadas o configuración explícita verificada; no se promete listar todos los modelos. Uso ausente se registra desconocido, incluso si conocemos una tarifa API.

Fuentes: [Codex no interactivo](https://learn.chatgpt.com/docs/non-interactive-mode), [Codex autenticación](https://learn.chatgpt.com/docs/auth), [OpenAI condiciones Europa](https://openai.com/policies/eu-terms-of-use/), [OpenAI contrato servicios](https://openai.com/policies/services-agreement/), [Claude ejecución](https://code.claude.com/docs/en/headless), [Claude instalación](https://code.claude.com/docs/en/setup), [Claude condiciones](https://code.claude.com/docs/en/legal-and-compliance). Verificar el contrato específico de la cuenta antes de habilitar una topología compartida; esta revisión no es una autorización contractual.

## Instagram skills: inventario real, sin instalación

Consultado árbol GitHub en commit `823c681b42be9ecff9f4db20eaf14d1ea45ec1a1`. Nueve skills: `ig-audience-insights`, `ig-caption-writer`, `ig-carousel-planner`, `ig-content-planner`, `ig-hashtag-strategist`, `ig-hook-extractor`, `ig-humanizer`, `ig-profile-optimizer`, `ig-repurposer`. LICENSE MIT leído. README orientado a copy/planificación, research Apify y publicación opcional Publora; el material audiovisual lo aporta el usuario. No es la skill de edición de la socia. No se auditó íntegramente el código de las nueve skills.

Propuesta: evaluar piezas de texto/planificación por separado, preservar licencia y atribución, revisar heurísticas y retirar herramientas no autorizadas del manifiesto importado. No incorporar publicación Publora ni instalar el paquete automáticamente: sería una nueva integración. Auditoría de código, dependencias y prompts requerida antes de reutilización.

Fuentes: [repositorio](https://github.com/sergebulaev/instagram-skills), [árbol fijado](https://github.com/sergebulaev/instagram-skills/tree/823c681b42be9ecff9f4db20eaf14d1ea45ec1a1), [licencia fijada](https://github.com/sergebulaev/instagram-skills/blob/823c681b42be9ecff9f4db20eaf14d1ea45ec1a1/LICENSE).

## Meta, Apify y Metricool

**Meta:** publicación e insights oficiales están documentados para cuentas profesionales. La documentación actual distingue rutas de login; no mezclar permisos de Instagram Login con Facebook Login/Unified Login. Insights depende de permisos y métrica. La publicación documentada obtiene media desde servidor accesible públicamente: un archivo localhost no basta. Diseñar staging temporal autorizado o mecanismo oficial alternativo validado, sin exponer originales ni abrir el PC a Internet. Versión Graph, scopes exactos, expiración, app review, cuotas y cuenta de prueba se fijarán en F5; nada publicado en esta sesión.

Fuentes: [publicación Meta](https://developers.facebook.com/documentation/instagram-platform/content-publishing), [insights Meta](https://developers.facebook.com/documentation/instagram-platform/insights). Las rutas antiguas redirigen o fallan; se utilizaron las páginas actuales.

**Apify:** API de runs y recuperación de datos documentadas; costes varían por Actor y modalidad. No hay Actor aprobado ni prueba de disponibilidad de campos. Exigir ID/build/schema/precio, límite y derechos antes de ejecutar. Un resultado público no implica permiso de reutilización audiovisual. Registrar procedencia, fecha y condiciones de retención; validar términos de fuente además de Apify. Algunas URLs antiguas fallaron; se localizaron las actuales. No se asume que las condiciones de la plataforma aprueban scraping de cualquier destino.

Fuentes: [runs y API](https://docs.apify.com/actors/development/builds-and-runs/runs), [precios de Actors](https://docs.apify.com/actors/monetize/pricing-and-costs), [condiciones Apify](https://docs.apify.com/legal/general-terms-and-conditions).

**Metricool:** ayuda oficial consultada indica acceso API en Advanced/Custom. Eso no valida el plan del propietario ni equivalencia con GlowLabs. Mantener baseline y comprobar funciones realmente usadas.

| Función | Cobertura propuesta GlowLabs | Validación pendiente |
| --- | --- | --- |
| Calendario/publicación Instagram | F5 con Meta y aprobación humana | Permisos, fiabilidad, formatos reales |
| Analytics e informes | F5, campos disponibles y objetivos explícitos | Comparar periodos, definiciones y exportaciones |
| Aprobaciones | F4/F5, versión exacta | Flujo de socia y roles |
| Mejores horas | Hipótesis/experimento con datos propios | Calidad de datos; no equivalencia garantizada |
| Research competidores | F3 con fuentes permitidas | Disponibilidad, derechos y baseline |
| Inbox, ads, SmartLinks, multiplataforma | Fuera del MVP | No prometer reemplazo |

Fuente: [Metricool planes y API](https://help.metricool.com/plans-add-ons-and-api-access-explained-xux1u).

## Qué falta verificar antes de integrar

Manifiestos multiarch de imágenes; versiones macOS mínimas conjuntas; Mac real; sandbox/cancelación por SO; versiones transitivas y avisos de seguridad; bibliotecas de auth y almacén de secretos; permisos de cuentas/planes; modelos realmente disponibles; telemetría CLI; términos y schema del Actor concreto; derechos de material; especificaciones/version API Meta; rúbrica de calidad; presupuestos y retención. Ningún elemento de esta lista se presenta como aprobado o probado.
