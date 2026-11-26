# Roadmap incremental

## Decisión vigente — servidor Windows y clientes web (2026-11-25)

El propietario confirma: su PC Windows será el servidor; la socia accede solo por navegador con login. Se ELIMINA la instalación local macOS, no se aplaza. No se realizan builds, scripts POSIX, CI ni despliegue específicos Linux en este alcance. El sistema de un futuro servidor se decidirá aparte. Las menciones anteriores a estas plataformas son históricas y quedan sustituidas por esta decisión. Se mantienen modularidad, backup/export y pruebas de cliente Safari/Chrome.

Claude Code con OAuth oficial elegido para pruebas; no tratarlo como una cuenta compartida ni reabrir esa elección como bloqueo genérico. Queda la comprobación técnica del login y ejecución, sin extraer tokens. Apify: presupuesto tentativo 20 USD/mes. Docker Desktop detectado en Inicio; verificar motor/Compose existente antes de instalar nada. No hay aplicación implementada ni acceso remoto habilitado.

Repriorización en evaluación (ADR-008): PC servidor del propietario y socia vía web. Adelantar acceso remoto autenticado antes del piloto; mantener Safari/Chrome y portabilidad Linux; aplazar pruebas de instalación Mac completa si se adopta esta topología. Docker Desktop localizado en Inicio; comprobar motor existente. Claude Code OAuth elegido; Apify 20 USD/mes tentativos. Los criterios Mac-local siguientes describen el plan original, pendiente de esta revisión explícita.

## Seguimiento — 2026-11-25

Fase 0 parcialmente realizada: lectura completa, inventario y aprobación funcional confirmada. Plan, backlog, contratos preliminares y ADRs preparados para revisión; selección exacta de dependencias, validación Mac y términos de topología compartida pendientes. Fases 1–7 no iniciadas. Primer slice propuesto VS-01: login → marca → job determinista → resultado/auditoría/coste. No se ha implementado ni instalado infraestructura.

Detalle y criterios por tarea en [BACKLOG.md](BACKLOG.md); puertas de fase y matriz de plataformas en [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md). La fase 0 no se considera cerrada por haber redactado documentación. F4 mantiene el bloqueo de recepción/revisión de skill; el alcance funcional ya no está bloqueado por aprobación de la socia.

No estimar fechas sin inspección y benchmarks. Cada fase requiere tests, documentación y demo; registrar decisiones y blockers.

## 0 — Descubrimiento y contratos
Inventario workspace, git y entorno; confirmar aprobación, skill y fuentes. Verificar documentación/licencias. Crear ADRs, ERD, contratos API/skills/provider/jobs/EDL/memory/ledger, threat model y backlog. Aceptación: dependencias y supuestos explícitos, alcance validado, plan reproducible.
## 1 — Fundaciones
Scaffold web/API/DB, migraciones, auth, RBAC, organizaciones, marcas, configuración, storage y jobs. Ledger básico y auditoría desde primer job. Aceptación: dos tenants aislados, pruebas negativas de acceso, login navegador Mac/Windows, backup/restore probado, job persistente y cancelable.
## 2 — IA, memoria y costes
Adaptadores CLI oficiales, capability discovery, skill registry, router, context builder, retrieval híbrido, feedback y dashboard económico. Aceptación: ejecutar tarea estructurada con proveedor autorizado, recuperar decisión histórica correcta sin fuga entre tenants, registrar uso desconocido como null, presupuesto y reintentos limitados, reconciliar costes de ejemplo sin doble conteo.
## 3 — Research y planificación
Integrar fuentes permitidas, cache/dedup, análisis cuantitativo y audiovisual, oportunidades, ideas, guiones y calendario. Aceptación: referencias verificables, distinguir hechos/hipótesis, reusar research público sin mezclar datos privados, QA humano y coste medido.
## 4 — Edición y revisión
Tras recibir skill, prototipo EDL/render, dos modos, assets originales, previews, comentarios timestamp, versiones, re-render y aprobación. Aceptación: editar material real autorizado, reproducir Safari/Chrome, corregir segmento, conservar versión anterior, invalidar aprobación tras cambios, medir coste completo y calidad.
## 5 — Meta y analytics
OAuth oficial, permisos, calendario, publicación tras aprobación, reconciliación, métricas, informes y objetivos. Aceptación: publicar en cuenta de prueba autorizada sin duplicados, bloquear no aprobados, manejar expiración y fallos, distinguir métricas no disponibles, comparar con Metricool.
## 6 — Piloto
Acceso remoto seguro, pruebas con socia, feedback, rendimiento, backups, límites, seguridad y evaluación de coste por Reel aprobado. Validar volumen real sin prometer cuotas. Medir horas ahorradas y tasa de aceptación. Ajustar router y skills según evidencia.
## 7 — Futuro SaaS (no MVP)
Migración storage/workers/cloud, managed inference, escalabilidad, billing y planes basados en costes reales, compliance y soporte. Modelos locales especializados solo tras dataset, evaluación y análisis económico.

## Criterios transversales de portabilidad
Fase 0: inventariar arquitectura del Mac, versiones y dependencias multiarch; definir matriz Windows/macOS/Linux. Fase 1: bootstrap/start/stop/doctor, Compose, migraciones y backup/restore en Windows y Mac; CI para lógica portable. Fase 2: autenticar y probar CLI oficiales en cada host, sin compartir sesiones; validar cancelación y rutas Unicode. Fase 4: render CPU en ambos, aceleración opcional y fallback probado, previews Safari/Chrome. Fase 6: piloto local en Mac y Windows, instancia compartida opcional, export/restore cruzado sin secretos. Fase 7: smoke test de despliegue Linux y migración de datos. Registrar evidencia y blockers; no declarar compatibilidad sin pruebas reales.
