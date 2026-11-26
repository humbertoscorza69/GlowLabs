# GlowLabs — especificación funcional maestra
Estado actualizado 2026-11-25: el propietario confirma que la socia aprobó todo el alcance funcional. La skill de edición sigue pendiente de entrega; esta aprobación no sustituye su revisión ni autoriza publicar o contratar servicios. Producto web para una agencia de marketing, inicialmente Instagram y Reels, con evolución a SaaS multi-tenant. Objetivo: reducir trabajo repetitivo y mejorar calidad, capacidad de producción y resultados comerciales, conservando control creativo humano. No garantizar viralidad ni ventas.

## Gestión de agencia y marcas
Organización/agencia → usuarios y roles → clientes/marcas → cuentas Instagram. Cada marca tiene identidad, audiencia, servicios, objetivos, restricciones, ejemplos, assets, perfiles de edición, calendario, memoria y estadísticas aislados. Permitir múltiples cuentas y usuarios autorizados. Objetivos configurables: reservas, ventas, leads, seguidores, entradas, etc.; cada objetivo tiene métrica, fuente, baseline, target y plazo. Conversiones externas requieren datos manuales o integraciones futuras; no inferir ventas desde likes.

## Investigación y oportunidades
Investigación periódica y bajo demanda con Apify y fuentes oficiales permitidas. Descubrir Reels, competidores, tendencias por industria, idioma, región y actualidad. Deduplicar, cachear y almacenar referencias, fecha, procedencia y métricas disponibles. Clasificar rendimiento relativo a baseline cuando exista. Analizar hooks, primeros segundos, narrativa, cortes, ritmo, transiciones, subtítulos, música, efectos, CTA y posibles explicaciones de rendimiento; distinguir hipótesis de hechos, no afirmar causalidad. Feed de oportunidades accionables con referencias y adaptación a marca. Reutilizar investigación pública entre clientes cuando permitido, nunca datos privados. Muestreo audiovisual adaptativo a escenas y eventos, audio/transcripción; no depender de un frame fijo cada dos segundos. Evaluar modelos multimodales con referencias reales.

## Estrategia y creación
Ideas, calendarios, hooks, guiones, captions, hashtags, CTA, propuestas de formatos, briefs de grabación y lista de tomas necesarias. Personalizar según objetivos, audiencia, marca, resultados y recursos disponibles. Generar lotes semanales reutilizando research, permitir nuevas tendencias durante la semana. Cinco a diez Reels semanales es un ejemplo de capacidad deseada, no cuota ni promesa contractual.

## Producción audiovisual
Subida de archivos, carpetas y arrastrar/soltar; originales inmutables, metadatos y previews. Dos modos: (1) edición según perfil de marca y skill de la socia; (2) adaptación de estructura/estilo de Reel de referencia a material propio. Selección de clips, cortes, ritmo, subtítulos, zooms, transiciones, música/SFX, B-roll y narrativa según capacidades validadas. No copiar contenido ajeno ni usar assets sin derechos. IA planifica EDL estructurado; pipeline determinista ejecuta y renderiza. La skill de edición de la socia está pendiente de recibir/inspeccionar; no inventar sus reglas. Preservar versiones, artefactos y reproducibilidad.

## Revisión humana
Reproductor web compatible Safari/Chrome, comentarios por timestamp y generales, solicitar corrección escrita, comparar versiones, revertir, aprobar/rechazar. Re-render parcial cuando técnicamente viable. Feedback con alcance: solo vídeo, preferencia permanente del cliente, regla de agencia o sugerencia global que requiere aprobación. No reescribir prompts base automáticamente. No editor manual ni timeline tipo CapCut. Aprobación ligada a versión exacta de vídeo y publicación; cambios relevantes invalidan aprobación.

## Publicación e insights
OAuth Meta por cuenta profesional, independiente de autenticación de IA. Autorización por cliente, permisos y app review, tokens seguros y renovación según API. Calendario, borradores, programación, publicación oficial tras aprobación humana, estados y errores, reconciliación de publicaciones para evitar duplicados. Métricas disponibles (alcance, vistas, interacciones, crecimiento, etc.), informes, comparaciones, experimentos y recomendaciones. Verificar disponibilidad por tipo de cuenta, permisos y versión API; no inventar datos de competidores. Investigar Metricool vs Meta + Apify (scheduling, analytics, inbox, ads, informes, mejores horas, SmartLinks, aprobaciones, multiplataforma); conservarlo temporalmente como baseline, no prometer reemplazo completo.

## Asistente y automatización
Chat contextual con selección explícita de agencia/cliente; tareas manuales y programadas coexistentes. Automatizaciones configurables para research, estadísticas, oportunidades e informes. Cola, progreso, cancelación, reintentos limitados, errores claros y resultados persistentes. No publicación sin aprobación. La socia actúa como directora creativa y QA, no como operadora técnica.

## Memoria y aprendizaje
Memoria independiente del proveedor: reglas, preferencias, hechos, hipótesis, feedback, decisiones, resultados históricos y contexto temporal. Recuperar información relevante incluso de hace meses sin cargar todo el historial. Guardar versiones y evidencia. Comparar con baseline, evaluar experimentos y aceptación humana. No convertir una observación aislada en regla universal. Aprendizaje inicial mediante datos y reglas aprobadas, no entrenamiento automático del modelo.

## Economía interna (obligatoria)
Medir coste de toda operación, Reel, cliente, agencia, proveedor y mes; gasto real, estimación comercial y coste atribuido diferenciados. Tokens/contexto/caché, investigación, render, almacenamiento, reintentos, tiempo humano, costes fijos. Dashboard interno, presupuesto y límites. No vender créditos ni implementar cobros todavía. Futuras tarifas se decidirán con datos reales y calidad por resultado aprobado.

## Fuera de MVP
Editor manual, apps nativas, gestión completa TikTok/YouTube, CRM, inbox DM, bots WhatsApp, Meta Ads, billing comercial, publicación sin aprobación, entrenamiento propio obligatorio, instalación local macOS y trabajo específico Linux. Arquitectura extensible, no implementar anticipadamente. Acceso web con credenciales desde Mac/Windows al servidor Windows del propietario.

## Servidor y acceso web — decisión vigente 2026-11-25
El PC Windows 11 del propietario ejecuta la plataforma, base de datos, workers, CLI y edición. La socia accede exclusivamente desde navegador con su usuario; no recibe código ni instala GlowLabs. Datos y memoria centrales, con aislamiento por organización. Instalación y recuperación probadas en Windows; cliente web en Safari/Chrome. Se elimina la instalación local Mac, no se aplaza. No hay trabajo específico Linux en el alcance actual; un futuro cambio de servidor se planificará por separado. Claude Code con OAuth oficial para las pruebas. Apify con presupuesto tentativo de 20 USD/mes. Acceso remoto autenticado antes de incorporar a la socia; no publicar automáticamente servicios por esta decisión.
