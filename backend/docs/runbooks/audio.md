# Audio local

El worker de audio prepara narración en español, usa WhisperX para alinear el guion con el audio y transcribe grabaciones cuando falta un guion utilizable. Piper ofrece Ald y Claude para México, Daniela para Argentina y Davefx para España. FFmpeg prepara PCM mono a 16 kHz y conserva el reloj de la narración.

## Instalar y ejecutar

Instala FFmpeg y FFprobe en `PATH`. Usa un entorno de audio separado del runtime de API. El caché predeterminado `var/models` almacena revisiones fijas y el preparador comprueba SHA-256. Descarga activos explícitamente y ejecuta la inferencia desde ese caché.

```powershell
$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) '.apve/audio-venv'
python -m uv sync --project backend --locked --no-dev --extra piper --extra whisperx
python -m uv run --project backend --no-sync backend/scripts/prepare_audio_models.py
python -m uv run --project backend --no-sync --env-file .env backend/workers/audio/main.py
```

El worker usa `APVE_AUDIO_MODELS_DIR`, `APVE_STORAGE_DIR`, `APVE_INTERNAL_API_URL`, `APVE_INTERNAL_TOKEN` y `RABBITMQ_URL`. `APVE_INTERNAL_API_URL` apunta a `http://127.0.0.1:8000` por defecto. Si ejecutas la API en Docker, Compose monta la caché del host como solo lectura en `/var/lib/apve/models`. La API usa ese montaje para detectar los perfiles de voz disponibles. Ejecuta el worker de audio en el host con la misma caché y directorio multimedia. Su `RABBITMQ_URL` debe usar el puerto AMQP publicado en el host.

Para instalar solo las voces ejecuta `python -m uv run --project backend --no-sync backend/scripts/prepare_audio_models.py --only piper`. Comprueba los perfiles con `available: true` en `/api/v1/media/voices`. El preparador fija la revisión y verifica los modelos, las configuraciones y las fichas. El worker usa este caché para los trabajos `audio.generate` y `audio.align`. [Ald](https://huggingface.co/rhasspy/piper-voices/blob/7d1912925c997866f80a3948d2122926c87a6058/es/es_MX/ald/medium/MODEL_CARD) · [Claude](https://huggingface.co/rhasspy/piper-voices/blob/7d1912925c997866f80a3948d2122926c87a6058/es/es_MX/claude/high/MODEL_CARD) · [Daniela](https://huggingface.co/rhasspy/piper-voices/blob/7d1912925c997866f80a3948d2122926c87a6058/es/es_AR/daniela/high/MODEL_CARD) · [Davefx](https://huggingface.co/rhasspy/piper-voices/blob/7d1912925c997866f80a3948d2122926c87a6058/es/es_ES/davefx/medium/MODEL_CARD)

Cuando falte un modelo o runtime, el trabajo registra un diagnóstico `audio.provider.unavailable`. La API presenta los perfiles disponibles localmente. Si la producción admite una versión sin voz puedes elegir el modo `none`.

## Referencias y sincronización

`AudioManifest` enlaza la fuente, la voz procesada, la alineación, los subtítulos y la configuración efectiva. `WordAlignment` utiliza límites de palabra en microsegundos y conserva el resultado `unaligned` con tiempos nulos cuando falta una medición fiable. Los offsets de normalización cuentan puntos de código Unicode. La transcripción de reconciliación se registra junto al guion, cuando se ejecuta ASR.

Las escenas narradas se buscan en orden en el guion normalizado. Los identificadores de palabra de cada escena toman la forma `<sceneId>-w<N>` en base uno. La numeración sigue las palabras escritas, de modo que «30%» conserva un solo ID aunque se pronuncie «treinta por ciento». Para un ID de escena de más de 120 caracteres se usa como prefijo `w:` seguido por los primeros 32 caracteres del SHA-256 del ID. Una discrepancia de guion y escena produce un error de audio con la escena afectada.

Si la voz se genera a partir del guion de las escenas, Piper sintetiza cada escena y conserva los límites exactos de sus muestras en el WAV combinado. WhisperX alinea cada tramo usando esos límites. El worker comprueba que el índice pertenezca al WAV y al guion de la producción antes de usarlo.

## Revisión de subtítulos en Studio

Al completar el render, el Inspector puede guardar una revisión del JSON de subtítulos. Cada revisión pertenece a la ejecución que generó la pista y queda registrada en el almacenamiento multimedia. El Inspector usa la última revisión y conserva los tiempos de palabra medidos por WhisperX. El MP4 descargable conserva los subtítulos que se compusieron durante su render.

Una narración más de 100 ms por encima de la duración objetivo se rechaza y requiere ajuste de guion o velocidad. La mezcla conserva la cantidad de muestras y la frecuencia de la voz. El Video DSL Compiler cuantiza las anclas semánticas a fotogramas y valida el límite de la escena.

Consulta los comandos de reproducción y las métricas observadas en el [benchmark](../benchmarks/audio.md).

## Corrección manual fuera de línea

Prepara `var/work/audio/edits.json` con la revisión actual y las palabras que quieres corregir. Usa `null` en ambos límites para marcar una palabra sin alineación. La operación conserva el audio y los artefactos anteriores, comprueba la revisión esperada y publica la nueva alineación, el manifiesto y los subtítulos en un directorio de revisión nuevo.

```json
{
  "expectedRevision": 1,
  "edits": [{ "wordId": "tecnologia-w5", "startUs": 2163000, "endUs": 3164000 }]
}
```

```powershell
python -m uv run --project backend --no-sync backend/scripts/correct_audio_alignment.py --source benchmarks/audio/tts-known/audio.json --output corrections/narrated-v2 --edits var/work/audio/edits.json
$apveRoot = (Get-Location).Path
pnpm --filter '@apve/render-worker' render produce "$apveRoot/backend/examples/narrated-word-anchor.json" "$apveRoot/var/media/corrections/narrated-v2.mp4" --narration "$apveRoot/var/media/corrections/narrated-v2/narration-bundle.json" --media "$apveRoot/var/media/corrections/narrated-v2/media-map.json"
```

La publicación del directorio de revisión es atómica. El historial de una producción administrada por la API permanece bajo el control del orquestador. La integración de esta operación con la API y Studio está pendiente.
