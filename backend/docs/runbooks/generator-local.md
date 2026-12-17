# Ejecutar APVE Generator

## Primer video sin servicios externos

Desde el directorio raíz, tras `pnpm bootstrap`:

```powershell
$apveRoot = (Get-Location).Path
$output = New-Item -ItemType Directory -Path (Join-Path $apveRoot ('var/evidence/render-smoke/' + [guid]::NewGuid()))
$video = Join-Path $output.FullName 'technology-motion.mp4'
pnpm --filter '@apve/render-worker' render produce "$apveRoot/backend/examples/technology-motion.json" $video --concurrency 3
ffprobe -v error -show_format -show_streams $video
```

`compile` valida el plan y escribe solo el DSL. `render` acepta únicamente un DSL compilado y validado. Para una muestra rápida usa `--frame 1410 --scale 0.5`. Para un tramo usa un rango de fotogramas inclusivo como `--range 1200:1450`. Cada archivo parcial es una salida independiente. El render completo mantiene un único reloj para las transiciones, pistas y voz. `--cache <ruta>` habilita la caché local con claves derivadas de la entrada y el perfil de render. Usa `--browser <ruta>` para indicar un Chromium compatible.

El motor usa Remotion 4.0.547. Comprueba el tipo de licencia que corresponde a tu organización antes de distribuir o ejecutar el producto comercialmente. [Términos de Remotion](https://www.remotion.dev/docs/license)

## Flujo integrado con Studio

1. Completa `.env` y aprovisiona la base lógica `apve` en la instancia PostgreSQL verificada. Inicia RabbitMQ y aplica las migraciones. [PostgreSQL](postgresql.md) · [RabbitMQ](rabbitmq.md)
2. Ejecuta `pnpm dev` para iniciar la API local, los workers TypeScript y Studio. Para ejecutar la API y Studio en Docker sigue el [arranque en Compose](postgresql.md#ejecutar-la-api-y-alembic-en-docker) y arranca `pnpm --filter @apve/render-worker dev` desde el host. En otra terminal ejecuta `pnpm --filter @apve/backend worker:quality` en cualquiera de los dos casos.
3. Abre Studio en `http://127.0.0.1:3001`. En el catálogo, crea o abre un proyecto. **Producciones → Nueva producción** abre el formulario del brief. **Renderizar** en Studio compila el plan abierto y arranca la generación del MP4. Si trabajas en un borrador, Studio crea y vincula su producción automáticamente con la configuración de audio del proyecto. Descarga el MP4 cuando el estado sea **Completada**.
4. Para narración, prepara los modelos y arranca el worker de audio en el host. Compose monta esa misma caché en la API para que Studio muestre las voces disponibles. [Runbook de audio](audio.md) · [Benchmark](../benchmarks/audio.md)
5. Para planificación asistida, usa una sesión ChatGPT dedicada del operador. Los modos manual y plantilla funcionan con las dependencias locales. [Worker creativo](codex-creativo.md)

La API publica documentación en `http://127.0.0.1:8000/docs`. `pnpm openapi:generate` regenera el contrato público y sus tipos para Studio. `pnpm openapi:check` comprueba que ambos estén actualizados.

En el formulario Asistido, abre **Tipologías de nicho** y marca una o varias opciones. **Usar automático** borra la selección y permite que el turno narrativo infiera la tipología. Al reutilizar un plan, las tipologías del brief quedan disponibles para una futura generación. [Taxonomía y ejemplos](../audits/cp-01/README.md#tipologías-de-nicho)

## Archivos locales

| Ruta | Uso |
| --- | --- |
| `var/media/` | Artefactos de producción, revisiones y caché de render. Compose monta esta ruta en la API y los workers. |
| `var/models/` | Modelos locales de audio. Compose los monta en la API y en Audio. |
| `var/backups/apve/` | Respaldos de la base de APVE y sus verificaciones por fecha. |
| `var/logs/` | Registros exportados por fase o servicio. Consulta los registros activos con `docker compose logs <servicio>`. |
| `var/evidence/` | Resultados de pruebas, auditorías y ejemplos de render, agrupados por fase y ejecución. |
| `var/cache/playwright/` | Caché local de navegadores de Playwright. Si se usa, configura `PLAYWRIGHT_BROWSERS_PATH` con la ruta absoluta. |
| `var/work/` | Copias de trabajo, herramientas y entradas locales de diagnóstico. |

Guarda cada resultado nuevo de pruebas o diagnóstico en el subdirectorio de su fase o tarea. Para recuperar un respaldo o localizar el resultado de una producción, usa su referencia registrada.

## Proyectos, apariencia y plantillas

- En el **Catálogo de proyectos**, selecciona **Abrir proyecto**. Studio guarda las escenas automáticamente cuando editas el plan. En **Configuración → Preferencias de producción** se guarda el brief predeterminado, la voz, el modo de producción y los datos o el audio que ya se importaron.
- En **Configuración → Apariencia de Studio**, elige un tema y un color de acento. **Guardar apariencia** aplica esa elección al proyecto abierto.
- En **Plantillas**, abre una plantilla original y edita escenas, capas y guion en Studio. **Guardar como plantilla** crea una copia para el proyecto abierto. Para continuar desde esa copia, abre **Plantillas del proyecto → Editar plantilla**. **Guardar revisión** conserva las revisiones anteriores.
- Las plantillas originales 2.0.0 incluyen un guion en español. **Nueva producción** ofrece **Voz local** de manera predeterminada al abrirlas. La lista de voces y su disponibilidad también aparecen en **Configuración**. Con los workers en ejecución, **Renderizar** genera la narración y **Descargar MP4** entrega el resultado completo.
- **Cambiar proyecto** vuelve al catálogo. Allí, el botón **Eliminar** de cada tarjeta solicita confirmación y elimina la configuración, las plantillas y las producciones del proyecto. Si hay trabajos pendientes o en ejecución, cancélalos o espera a que terminen antes de volver a intentarlo.
- Ajusta el volumen de reproducción con el deslizador situado junto al icono de altavoz. El mismo nivel se aplica al plan y al video renderizado en la previsualización.

## Guion y audio en el Inspector

1. Selecciona una escena. **Propiedades** y **Guion** guardan los cambios automáticamente en el borrador o en la producción editable. La **X** al final de cada capa la elimina de la escena. Conserva una capa visual como mínimo.
2. En **Audio**, selecciona la voz de la producción. Studio guarda la elección automáticamente. Usa **Reproducir** en la previsualización para escuchar el guion de la escena con esa voz.
3. Después de renderizar con voz, **Subtítulos del render** muestra los subtítulos y los tiempos de cada palabra de la escena. **JSON de palabras y tiempos** muestra la alineación medida de la escena en microsegundos. **Editar propiedades JSON** abre el texto, el estilo y los tiempos de los subtítulos. Los cambios válidos se guardan como revisión de la ejecución y aparecen en el Inspector. Cada MP4 conserva los subtítulos de su render.
4. Para modificar las escenas de un video completado, pulsa **Editar como borrador** en la barra de Studio y renderiza una nueva producción con los cambios.

## Datos

**Entrada creativa** selecciona un tipo de entrada principal. **Prompt** y **Descripción narrativa** guardan instrucciones y el desarrollo del video en el mismo campo del brief. **Guion** aporta el texto para narrar y **Datos estadísticos** aporta tablas. Para producir un video con datos y narración, importa la tabla y escribe el guion de cada escena en el Inspector.

Studio importa tablas JSON, CSV UTF-8 y XLSX mediante la opción **Datos estadísticos**. La tabla CSV usa encabezados en la primera fila. Para conservar la unidad, indícala en el encabezado, por ejemplo `Energía [kWh]`. El importador acepta valores y fechas de la primera hoja de Excel. Las hojas con fórmulas requieren exportar previamente los valores.

En el inspector elige un conjunto, una columna numérica y las etiquetas. Una capa puede referenciar datos en `props.dataset` mediante `id`, `labelKey`, `valueKey`, `xKey` opcional y los índices de fila, comenzando en cero. El compilador comprueba la fuente, la unidad, los valores y la capacidad del componente. Los datos sintéticos de los ejemplos se identifican en pantalla.

## Incidencias en Windows

La API usa el event loop selector de asyncio para la conexión psycopg. Si se inicia directamente mediante Uvicorn en Windows, usa `--loop asyncio:SelectorEventLoop`. Las tareas de render con 3D requieren Chromium con WebGL. Comienza con una concurrencia de dos o tres y comprueba la memoria disponible antes de aumentarla. Un alias o puerto Docker inesperado debe verificarse antes de cambiar la configuración de la base.
