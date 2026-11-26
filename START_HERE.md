# Inicio de sesión Codex

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

## Última propuesta — servidor en PC del propietario

El propietario propone centralizar el piloto en su PC y dar acceso web a la socia. Recomendación favorable, registrada en ADR-008 de DECISIONS.md: replantear instalación Mac completa como aplazada, conservar pruebas de navegador Mac y destino Linux. No ejecutar todavía el plan anterior de dos instalaciones sin incorporar esta revisión. Claude Code OAuth elegido; Apify existente con presupuesto tentativo 20 USD/mes. Docker Desktop encontrado en menú Inicio; motor/CLI aún sin verificar. Ver docs/sessions/2026-11-25-02.md.

## Estado vigente — 2026-11-25

Handoff inicial leído íntegramente e inventario realizado. El propietario confirma aprobación completa del alcance por la socia; su skill de edición sigue pendiente. Ambos usan Claude con un plan declarado de 100 USD, sin identificar modalidad exacta. Mac sin modelo/versión conocidos: diseñar Intel y Apple Silicon, verificar requisitos y probar equipos reales; no prometer cualquier hardware sin límite.

No hay aplicación ni repositorio Git inicializado. Docker no detectado; Codex CLI autenticado con ChatGPT, Claude CLI instalado sin login detectado. No hay pruebas de ejecución Mac/Linux. No se inició implementación: primero se presenta el plan solicitado.

Tras los seis documentos originales, leer [plan técnico](IMPLEMENTATION_PLAN.md), [backlog](BACKLOG.md), [inventario e investigación](ENVIRONMENT_AND_RESEARCH.md), [contratos preliminares](CONTRACTS_DRAFT.md), [protocolo entre sesiones](SESSION_PROTOCOL.md) y [última sesión](docs/sessions/2026-11-25-01.md). Los estados actuales prevalecen sobre supuestos históricos del prompt inicial reproducido abajo. Próximo paso: revisar F0-03 y resolver dependencias para VS-01; no volver a preguntar si la socia aprobó el alcance.

## Handoff original (contexto histórico)

Abre la carpeta GlowLabs del Escritorio como workspace autorizado en Codex. Copia estos seis archivos a su raíz. Prompt inicial sugerido:

> Lee AGENTS.md y todos los documentos del proyecto GlowLabs. Inspecciona el workspace y el entorno Windows, diseñando también para macOS y Linux sin cambios destructivos. Consolida un plan técnico ejecutable, inventario, contratos, esquema de datos, ADRs y backlog con criterios de aceptación. Comprueba si existe la skill de edición de mi socia. No asumas que la propuesta funcional está aprobada; pregúntame por ese estado antes de implementar funcionalidades. Verifica las integraciones y licencias pendientes. Propón el primer vertical slice y explícame los blockers. Mantén estos documentos actualizados para que futuras sesiones puedan continuar sin perder contexto.

El propietario desarrolla en Windows 11, Ryzen 9 9900X, 32 GB RAM, RTX 5060 8 GB, SSD NVMe; Docker, Node, Python y Rust disponibles según información previa (verificar versiones). La socia usa Mac y podrá ejecutar una instalación local completa para pruebas o acceder por navegador a una instancia compartida. El desarrollo comienza en el PC del propietario; producción futura en Linux. La carpeta puede estar vacía; no se presupone código existente. Este paquete es un handoff documental, no una aplicación implementada.

## Requisito prioritario actualizado
Diseñar desde el inicio para ejecución completa en Windows 11 y macOS, no solo acceso desde navegador. Preparar Linux futuro. Inspeccionar el host actual, solicitar datos del Mac cuando sean necesarios, definir matriz de pruebas, scripts portables y adaptadores de CLI por host. No asumir acceso al Mac ni declarar pruebas no ejecutadas.
