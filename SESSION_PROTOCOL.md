# Protocolo de continuidad y coordinación

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.


2026-11-25. Aplica a futuras sesiones y delegaciones; no requiere agentes permanentes.

## Al comenzar

1. Leer AGENTS, START_HERE, MASTER_SPEC, ARCHITECTURE, ROADMAP y DECISIONS; después IMPLEMENTATION_PLAN, BACKLOG y último handoff en docs/sessions.
2. Inspeccionar workspace, git status, rama/base y cambios existentes. Si no hay Git, no asumir historial ni worktrees disponibles. Nunca reset/clean para obtener una carpeta limpia.
3. Seleccionar ID del backlog con dependencias resueltas y alcance autorizado. Registrar responsable, rama/worktree, commit base, rutas asignadas, criterio de aceptación y estado. Antes de paralelizar, un integrador publica asignaciones sin solapamientos; editar el mismo backlog en varias ramas no es un mecanismo de bloqueo.
4. Si hay trabajo de otro agente en las mismas rutas, coordinar antes de editar. No duplicar tarea por silencio de un chat ni declarar terminado lo que no se probó.

## Durante la tarea

- Una rama/worktree por tarea cuando exista Git; una migración/contrato compartido con propietario único. El integrador mantiene orden de migraciones, locks, contratos y documentación central.
- Delegaciones temporales con objetivo, rutas de escritura, dependencias, inputs/outputs y pruebas. Revisiones read-only pueden ser independientes; no paralelizar cambios acoplados sin contrato acordado. Respetar las reglas de autorización de agentes de la sesión.
- Agentes de desarrollo son distintos de agentes de producto: los primeros colaboran en código; los segundos ejecutarán jobs con tenant, límites y ledger. Ninguno se mantiene permanentemente por marca.
- Commit pequeño por slice, sin secretos, assets privados, venv/node_modules ni outputs de CLI. Revisar diff, pruebas y atribuciones antes de integrar.
- Registrar ADR propuesto si cambia alcance/arquitectura. No convertir una recomendación técnica en aprobación del propietario.
- No sincronizar memoria de cliente mediante chats de Codex. La memoria de producto vive en DB; documentación y handoffs contienen contexto técnico sanitizado.

## Al cerrar

Crear `docs/sessions/AAAA-MM-DD-NN.md` con: objetivo/IDs, autorización, commit base/final si existe, archivos cambiados, decisiones y su estado, comandos/pruebas y resultados, no ejecutado, blockers y siguiente paso exacto. Actualizar BACKLOG/ROADMAP y DECISIONS cuando corresponda. No registrar secretos, datos de clientes ni razonamiento privado del modelo.

Integrador revisa diffs y pruebas, resuelve conflictos y ejecuta checks del slice integrado. Una tarea aislada que pasa tests no garantiza que el conjunto pase. Handoff identifica quién puede continuar y qué falta; el chat es apoyo, no fuente única.

## Estado actual de coordinación

Planificación terminada para revisión; no hay tareas de implementación reclamadas, agentes activos adicionales, ramas ni worktrees. Próxima tarea: revisión técnica de F0-03 y resolución F0-04/F0-05 para VS-01. La aprobación funcional de la socia está confirmada; la implementación todavía no se ha iniciado, conforme a la petición del propietario.
