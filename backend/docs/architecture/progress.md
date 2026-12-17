# Registro de fases

## Fase 0

El directorio de APVE estaba vacío y carecía de un repositorio Git al iniciar el trabajo. La máquina disponía de Python 3.12.10, Node.js, pnpm, Docker CLI y Docker Compose v5.0.2. El contexto Docker era `desktop-linux`; el daemon y su named pipe estaban ausentes. `docker ps` no pudo inspeccionar el contenedor central. `pg_isready` no recibió respuesta en los puertos `543`, `5432` y `5433` de loopback. Se detectó un servicio Windows PostgreSQL 18 separado y se dejó intacto.

Se validó el bootstrap en una instancia desechable PostgreSQL 18.6 sobre Windows. La sesión probó inspección inicial, rechazo de identificador incorrecto, creación de base y roles, instalación de `pg_trgm`, repetición idempotente, autenticación SCRAM, DML y secuencias como runtime, rechazo de DDL y tablas temporales, y lectura de identidad por el migrador. Una base desechable auxiliar conservó su registro de control y sus permisos. La introducción de una ACL incompatible en `apve` produjo un rechazo y conservó el permiso observado para revisión.

En la verificación posterior, `postgres_central` estaba saludable en el proyecto `base_datos`, con PostgreSQL 16.14, puerto publicado `5433` y alias `postgres_central` en `red-central-infra`. Se aprovisionó la base `apve` con `apve_app` y `apve_migrator` y se verificó la huella del catálogo de las demás bases antes y después. Ambos roles se autentican por el puerto publicado. [Runbook](../runbooks/postgresql.md)

## Fases 1 a 3

El compilador y Remotion generaron tres MP4 manuales de 80, 70 y 90 segundos. FFprobe confirmó H.264, AAC, 1080 × 1920 y 30 FPS en cada video. Los planos y fotogramas de referencia documentan los casos 2D y 3D. [Evidencia de Generator](../benchmarks/generator.md)

El flujo HTTP manual completó una producción en FastAPI, PostgreSQL desechable, RabbitMQ, Remotion y el Quality Worker. Las pruebas cubren entrega duplicada, cancelación y expiración de un lease creativo. El proyecto Compose `apve` arrancó RabbitMQ y FastAPI contra la base central luego de aplicar `0005_asset_reviews` con el servicio puntual `migrate`. La API respondió `ready`. En PostgreSQL 16.14 desechable, se verificó una segunda ejecución idempotente y el rechazo de un identificador de instancia incorrecto. [Flujo Docker](../runbooks/postgresql.md#ejecutar-la-api-y-alembic-en-docker) · [Fiabilidad](../runbooks/workflow-reliability.md)

Se verificaron las migraciones del catálogo, la búsqueda y la inmutabilidad de versiones y snapshots. La importación de JSON, CSV y XLSX conserva las unidades y la fuente. El compilador rechaza referencias estadísticas sin procedencia o con unidades incompatibles.

## Fases 4 y 5

Piper y WhisperX generaron y alinearon narración en español sin llamadas a APIs de audio. El video de verificación llegó a `COMPLETED` por HTTP. El KPI aparece en el fotograma 62. Una corrección manual versionada lo mueve al 65 conservando el WAV y la alineación original. El benchmark especifica qué se midió, el alcance de las muestras y las comparaciones pendientes, incluida MFA y una muestra peruana autorizada. [Benchmark de audio](../benchmarks/audio.md) · [Flujo de audio](../runbooks/audio.md)

Se verificaron los esquemas de salida del Codex SDK y las reservas concurrentes de presupuesto. El recorrido real por HTTP y RabbitMQ pasó a `WAITING_FOR_AUTH` al faltar una sesión dedicada del operador. Queda pendiente la primera llamada creativa con una cuenta de ChatGPT autorizada para APVE. [Worker creativo](../runbooks/codex-creativo.md)

## Fases 6 y 7

Studio permite editar escenas, abrir plantillas, vincular datos y seguir el historial por eventos. Las capturas validan la presentación en escritorio y móvil. La corrección de tiempos de palabras se verificó mediante la herramienta local de audio. [Escritorio](../../examples/results/studio-desktop.png) · [Móvil](../../examples/results/studio-mobile.png)

El servicio `studio` del proyecto Compose `apve` usa una imagen de Next.js standalone y publica en `127.0.0.1:3001`. Chromium cargó el HTML, los archivos estáticos y la lista de proyectos desde la API. El puerto `3000` estaba ocupado por Langfuse. [Arranque en Docker](../runbooks/postgresql.md#ejecutar-la-api-y-alembic-en-docker)

Una producción iniciada desde Studio pasó por render previo, render final y control de calidad en el entorno aislado. Chromium descargó el MP4 desde su pantalla de producción. El SHA-256 local coincide con el artefacto publicado por la API. Pasaron los cuatro casos de Playwright, incluidos la edición de escenas, la descarga real, el recurso aprobado y la revisión de escritorio y móvil. [MP4 descargado](../../examples/results/studio-download.mp4) · [FFprobe](../../examples/results/studio-download.ffprobe.json) · [Evidencia de descarga](../../examples/results/studio-download-evidence.json)

La versión `interface.notification-banner@1.1.0` se revisó con un fotograma real. Antes de la aprobación, quedaba excluida de la búsqueda pública y el registro rechazaba congelarla en un plan. Después de la aprobación explícita en la base desechable, Playwright validó que Studio la muestra y puede incorporarla en una escena. [Fotograma revisado](../../examples/results/notification-review.png) · [Reporte de aprobación](../../examples/results/notification-approval-report.json)

Una segunda producción HTTP reutilizó la notificación con un mensaje de advertencia. Su snapshot contiene únicamente las dos versiones aprobadas usadas en la escena. El video llegó a `COMPLETED` y superó el control multimedia. [MP4 de reutilización](../../examples/results/notification-reuse.mp4) · [Snapshot y verificación](../../examples/results/notification-reuse-evidence.json)

## Fase 8

TLC recorrió 47.515 estados distintos con profundidad 53 y sin violaciones encontradas. Es una verificación acotada del modelo de cancelación, leases, duplicados y publicación. Las 120 lecturas del benchmark de API fueron exitosas frente al entorno aislado. [TLC](../../verification/formal/tlc-report.txt) · [Mediciones](../benchmarks/generator.md)

## Pendientes del alcance completo

- Primera producción asistida con sesión de ChatGPT autorizada y medición real del presupuesto de Codex.
- Comparación con MFA, evaluación con muestras peruanas autorizadas y anotaciones humanas de los límites de palabra.
- Corrección manual de alineación desde Studio. La operación actual está disponible mediante el runbook de audio.
- Ampliación de la biblioteca audiovisual avanzada y verificación del render bajo las condiciones del entorno de operación.

Compose validó los tres archivos de configuración. El broker de integración RabbitMQ 4.2.9 se ejecutó en un entorno WSL desechable con Erlang/OTP 27.3.4.6. Los cuatro exchanges topic se importaron y el broker confirmó su durabilidad. Se comprobó acceso al listener AMQP desde Windows. Esta ejecución usó el binario genérico, por lo que la compilación de la imagen API y el despliegue mediante Docker aún requieren un daemon disponible.

## Fase 4

Piper y WhisperX se ejecutaron localmente con modelos fijados por revisión y SHA-256. WhisperX validó los caminos de guion conocido y transcripción previa. La producción corta de prueba generó un MP4 H.264/AAC y mostró el KPI en el fotograma calculado a partir de la palabra «30%». [Benchmark de audio](../benchmarks/audio.md)

Studio guarda el plan, las preferencias y la apariencia por proyecto. PostgreSQL aplica revisiones optimistas y protege la eliminación mientras haya trabajos activos. Las copias de plantillas guardan revisiones independientes. Alembic aplicó `0006_project_configs` y `0007_project_templates` y el flujo se probó con PostgreSQL desechable. [Uso en Studio](../runbooks/generator-local.md#proyectos-apariencia-y-plantillas)

Las tres plantillas 2.0.0 se renderizaron completas con Piper y WhisperX. FFprobe verificó H.264/AAC a 1080 × 1920 y FFmpeg midió un RMS entre −18,28 y −18,17 dBFS. [Oficina, 62,68 s](../../examples/results/business-automation-narrated.mp4) · [Tecnología, 74,28 s](../../examples/results/technology-motion-narrated.mp4) · [Datos 3D, 69,27 s](../../examples/results/3d-data-storytelling-narrated.mp4)

El flujo de Playwright con `APVE_E2E_PROJECTS=1` comprueba el tema y el plan guardados después de recargar Studio, la revisión anterior de una plantilla, la síntesis local, la descarga desde el navegador y la eliminación del proyecto de prueba. El MP4 descargado midió 5,14 s y −16,60 dBFS RMS. [Descarga de prueba](../../examples/results/studio-download-narrated.mp4)

Studio abre en el catálogo y entra al editor al seleccionar un proyecto. Playwright verificó la paginación del catálogo, el cambio de proyecto, las listas de producciones y cola filtradas y el diseño en anchos de escritorio y móvil. El flujo de render real comprobó que el volumen al 35 % y el silencio se aplican al MP4 en la previsualización. [Flujo de Studio](../runbooks/generator-local.md#flujo-integrado-con-studio)

El Inspector guarda el plan en el borrador o en una producción editable y reproduce la voz local del guion de la escena seleccionada. Playwright verificó la escucha en la segunda escena, el guardado con control de versiones y la activación de la voz en una producción inicialmente silenciosa. El render real mostró el guion editado en los subtítulos y entregó un MP4 de 3,58 s con audio AAC a −18,39 dBFS RMS. También pasaron `pnpm check` y `pnpm openapi:check`. [Guion y audio en el Inspector](../runbooks/generator-local.md#guion-y-audio-en-el-inspector)

El Inspector guarda los cambios automáticamente. Playwright confirmó que el título y la eliminación de una capa persisten al recargar, que el guion y la voz se guardan sin botones, y que la edición JSON queda como revisión de subtítulos. Las cuatro voces Piper sintetizaron audio local. El render de prueba con Davefx produjo un MP4 con subtítulos visibles y audio AAC a −18,97 dBFS RMS. Pasaron `pnpm check` y `pnpm openapi:check`. [Guion y audio en el Inspector](../runbooks/generator-local.md#guion-y-audio-en-el-inspector)

Studio muestra el JSON de alineación por escena y distingue los tiempos medidos de la revisión editable de subtítulos. Playwright verificó `startUs` y `endUs` con audio real. Una prueba independiente compiló un borrador y descargó su MP4 desde **Renderizar** sin abrir el formulario. El reintento tras una escritura de plan interrumpida reutilizó la misma producción. [Flujo de Studio](../runbooks/generator-local.md#flujo-integrado-con-studio)

Al combinar escenas con y sin narración, el compilador coloca los tramos del WAV en sus escenas y traslada los tiempos de subtítulos y eventos anclados a palabras. Conserva la duración prevista de cada escena y la amplía cuando el audio lo requiere. Los dos planes que fallaban con `TRANSITION_BOUNDS` volvieron a compilar con 83 s de duración total y voz en el segundo 75. Playwright, con `APVE_E2E_LIVE=1`, renderizó y descargó desde Studio un MP4 de 9,003 s en H.264/AAC. FFmpeg comprobó el silencio al inicio y midió −15,98 dBFS RMS en los primeros dos segundos de la escena narrada. Los subtítulos se verificaron en un fotograma del MP4. Pasó `pnpm check`. [Prueba de Studio](../../../frontend/tests/flows.spec.ts#L90)
