# Benchmark local de audio

Piloto ejecutado el 28 de noviembre de 2026. Windows 11, Intel Core i7-10750H, 12 hilos lógicos, 31,9 GiB RAM, Python 3.12.10, Piper 1.8.0, WhisperX 3.8.6, PyTorch 2.8.0 CPU, CTranslate2 4.9.1 en `int8`, FFmpeg y FFprobe 8.1.1. Los modelos se cargaron desde disco con Hugging Face y Transformers en modo fuera de línea. Uso observado de servicios de audio de pago: cero. El pico de memoria del proceso Python fue de 3.238.682.624 bytes (3,02 GiB). La ejecución usó CPU.

## Alineación y ASR

La cobertura es la proporción de palabras con inicio y fin medidos. El factor de tiempo real divide el tiempo de la etapa por la duración del audio. WER y CER dividen la distancia de edición de la transcripción normalizada por el número de palabras o caracteres de referencia. El error de cuantización es la distancia del inicio fonético medido al fotograma más próximo a 30 FPS. Se usa el percentil de rango más cercano.

Umbrales del piloto: cobertura igual o superior al 90 %, cero intervalos inválidos y error P95 de cuantización de hasta 16,67 ms. Para límites acústicos contra anotaciones humanas, el objetivo de evaluación será mediana de hasta 80 ms y P95 de hasta 180 ms. El informe JSON conserva nulos los errores acústicos del piloto, que usó una transcripción humana sin anotación temporal independiente.

| Entrada | Duración | Palabras | Ruta | Tiempo de etapa | RTF | Cuantización mediana / P95 |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Piper, guion conocido | 6,629 s | 14/14 | CTC directo | 41,44 s | 6,25 | 8,33 / 16,33 ms |
| Voz humana, guion conocido | 2,741 s | 3/3 | CTC directo | 8,09 s | 2,95 | 2,00 / 15,67 ms |
| Misma voz humana, guion desconocido | 2,741 s | 3/3 | WhisperX ASR y CTC | 23,81 s | 8,68 | 13,33 / 14,00 ms |

WER y CER fueron 0 en las tres palabras de la muestra humana. Es un caso de verificación funcional. El proceso de ASR emitió un aviso sobre TorchCodec en Windows y completó la decodificación con FFmpeg de sistema. [Informe JSON](../../examples/results/audio-pilot.json)

Se midió el TTS de dos ejecuciones del guion del escenario con el mismo hash de WAV. Se ensayó una voz mexicana grabada por AlexCovarrubias y publicada en dominio público, «Estados Unidos Mexicanos». [Ficha de la grabación](https://commons.wikimedia.org/wiki/File:Es-mx-Estados_Unidos_Mexicanos.ogg)

MFA queda pendiente de ejecutar junto al modelo acústico Spanish MFA y su diccionario de Latinoamérica. El contraste de error acústico necesita límites de palabra independientes con medida de incertidumbre. Falta una muestra peruana autorizada. Stable-ts y NeMo siguen como candidatos de evaluación si los resultados comparables justifican ampliar el estudio. [Modelo acústico MFA](https://mfa-models.readthedocs.io/en/latest/acoustic/Spanish/index.html) · [Diccionario latinoamericano MFA](https://mfa-models.readthedocs.io/en/latest/dictionary/Spanish/Spanish%20%28Latin%20America%29%20MFA%20dictionary%20v2_0_0.html)

## Síntesis

La comparación ejecuta Piper Ald México y Kokoro 0.9.4 con EF Dora sobre dos guiones idénticos normalizados. Los guiones cubren porcentajes, cifras, siglas, nombres, inglés intercalado y dos ritmos. Los informes registran el tiempo, duración, factor de tiempo real y hash de cada WAV. El benchmark mide rendimiento y estabilidad básica. La comparación perceptual, revisión de pronunciación y generalización entre acentos requieren una escucha humana con un protocolo común.

| Motor | Inicialización | Automatización a 1,00× | Lima a 0,90× |
| --- | ---: | ---: | ---: |
| Piper Ald | 1,50 s | 8,59 s de síntesis / 6,63 s de audio | 1,20 s / 8,88 s |
| Kokoro EF Dora | 8,67 s | 5,24 s de síntesis / 6,35 s de audio | 10,75 s / 8,83 s |

Piper carga el modelo al sintetizar cada guion. Kokoro carga el modelo en la etapa de inicialización y lo reutiliza en ambos guiones. Los tiempos representan una ejecución por combinación. [Informe Piper](../../examples/results/audio-tts-piper.json) · [Informe Kokoro](../../examples/results/audio-tts-kokoro.json)

Piper queda como voz predeterminada del perfil inicial por el acento mexicano disponible, la integración operativa y la reproducibilidad del archivo probado. La ficha del modelo y las licencias del código y de los datos se conservan separadas. Piper 1.8.0 usa GPL-3.0-or-later. El repositorio de voz Ald declara MIT, sus datos propios se indican como Unlicense y la voz base declara CC0. El modelo Kokoro-82M declara Apache-2.0. [Licencias de Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) · [Ficha de Ald](https://huggingface.co/rhasspy/piper-voices/blob/7d1912925c997866f80a3948d2122926c87a6058/es/es_MX/ald/medium/MODEL_CARD) · [Ficha de Kokoro](https://huggingface.co/hexgrad/Kokoro-82M)

El modelo CTC de Jonatas Grosman declara Apache-2.0. Para ASR, la conversión Whisper Small de Systran declara MIT. El VAD incluido por WhisperX se comprueba contra el hash de la versión instalada. [Modelo CTC](https://huggingface.co/jonatasgrosman/wav2vec2-large-xlsr-53-spanish) · [Ficha de Whisper Small](https://huggingface.co/Systran/faster-whisper-small) · [VAD de WhisperX](https://github.com/m-bain/whisperX/blob/v3.8.6/whisperx/vads/pyannote.py)

## Video sincronizado

WhisperX midió el inicio de «30%» (`tecnologia-w5`) en 2.083.000 µs. El compilador asignó el frame 62, con error de cuantización de 16,33 ms. La inspección visual de los fotogramas 61, 62 y 73 confirma que el KPI aparece en el 62 y después avanza. FFprobe confirmó 1080 × 1920, 30 FPS, H.264, AAC, 199 fotogramas y 6,635 segundos. FFmpeg midió −18,3 dB de nivel medio y −3,0 dB de pico. [Video](../../examples/results/narrated-word-anchor.mp4) · [Fotogramas](../../examples/results/narrated-word-anchor.frames.png) · [FFprobe](../../examples/results/narrated-word-anchor.ffprobe.json) · [WAV](../../examples/results/narrated-word-anchor.wav)

Una ejecución por HTTP con PostgreSQL y RabbitMQ aislados completó síntesis, alineación, compilación, previsualización, render y validación. El DSL persistido emitió el mismo evento en el fotograma 62. [Evidencia HTTP](../../examples/results/audio-http-run.json)

Una corrección manual sintética cambió el inicio de la palabra a 2.163.000 µs. La revisión 2 recompiló la aparición del KPI en el fotograma 65. El WAV conservó su SHA-256 y la alineación original permaneció intacta. [Evidencia de revisión](../../examples/results/audio-manual-correction.json)

## Reproducir

Desde la raíz, usa el entorno descrito en el [runbook de audio](../runbooks/audio.md). La grabación pública tiene SHA-256 `39a49dd0ee2a657d01806b17b783bcf0a261eb7933d1162e2d1cd90aa47cb591`.

```powershell
New-Item -ItemType Directory -Path var/media/samples/human -Force | Out-Null
curl.exe -fLsS https://upload.wikimedia.org/wikipedia/commons/b/b9/Es-mx-Estados_Unidos_Mexicanos.ogg -o var/media/samples/human/mx-states.ogg
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:OMP_NUM_THREADS = '2'
$env:MKL_NUM_THREADS = '2'
python -m uv run --project backend --no-sync backend/scripts/benchmark_audio.py --human-audio var/media/samples/human/mx-states.ogg
$apveRoot = (Get-Location).Path
pnpm --filter '@apve/render-worker' render produce "$apveRoot/backend/examples/narrated-word-anchor.json" "$apveRoot/var/media/benchmarks/audio/narrated.mp4" --narration "$apveRoot/var/media/benchmarks/audio/tts-known/narration-bundle.json" --media "$apveRoot/var/media/benchmarks/audio/tts-known/media-map.json"
```

El script acepta `--annotations` con listas por caso `tts-known`, `human-known` o `human-unknown` y entradas JSON `wordId`, `startUs`, `endUs`. Usa palabras del `alignment.json` de cada caso y límites de audio anotados independientemente.

Para repetir la comparación TTS, prepara los modelos de Kokoro y ejecuta el candidato en su entorno independiente. Los dos informes quedan en `var/media/benchmarks/audio-tts`.

```powershell
python -m uv run --project backend --no-sync backend/scripts/prepare_audio_models.py --only kokoro
python -m uv run --project backend --no-sync backend/scripts/benchmark_audio_tts.py piper
python -m uv venv .apve/kokoro-venv
python -m uv pip install --python .apve/kokoro-venv/Scripts/python.exe kokoro==0.9.4 espeakng-loader==0.2.4 torch==2.8.0 numpy==2.5.5 transformers==5.24.1 misaki==0.9.4
$env:PYTHONPATH = Join-Path (Get-Location) 'backend/src'
.apve/kokoro-venv/Scripts/python.exe backend/scripts/benchmark_audio_tts.py kokoro
```
