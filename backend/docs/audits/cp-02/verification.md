# Verificación de CP-02

## Evidencia local

Se usaron Piper 1.8.0 con `es_MX-ald-medium`, FFmpeg 8.1.1 y WhisperX 3.8.6 con ASR y alineador en CPU. Los modelos ya estaban en la caché local. Se aplicó el modo offline durante la ejecución.

| Caso | Objetivo | Resultado | Duración | Palabras alineadas | Pico | Muestras saturadas | Subtítulos |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| [Voz generada](evidence/generated.json) | 8,500 s | `READY` | 8,459875 s | 13/14 | −1,408 dBFS | 0 | 4 |
| [Pista importada](evidence/imported.json) | 4,000 s | `BLOCKED_DURATION` | 8,459875 s | 13/14 | −1,408 dBFS | 0 | Deshabilitados |
| [Sin narración](evidence/none.json) | 8,500 s | `READY` | 8,500 s declarados | El reloj carece de palabras | — | — | — |

El presupuesto del caso generado fue 7,440 s y 18 palabras habladas. La pista procesada contiene 135 358 frames a 16 kHz y su reloj difiere en 11 µs del original. La alineación agrupa «treinta por ciento» en el intervalo editorial de «30%» y «a pe i» en el de «API». La palabra «confiables» quedó pendiente con ambos tiempos en `null`. El caso importado conserva el SHA-256 del original `fb3ef7b305fed3590e02255ee2685622f575ba6485b9b7d94eed74de4d6f6b52`. Los dos WAV procesados tienen SHA-256 `650d10e143ff0880e78fb78f4070468b3a52b908aadd4ab84985036efdef87df`. La revisión perceptual permanece pendiente.

[Pista WAV procesada](evidence/audio/generated/narration.wav) · [Alineación](evidence/audio/generated/alignment.json) · [Subtítulos](evidence/audio/generated/captions.json) · [Manifiesto](evidence/audio/generated/audio.json)

Pyannote informó que TorchCodec no encontró sus DLL compatibles. Los adaptadores de APVE completaron la decodificación vía FFmpeg y las tres ejecuciones concluyeron. La primera pasada con el volumen anterior detectó una muestra al límite PCM. La repetición con volumen 0,85 produjo las métricas de la tabla.

## Pruebas de aceptación

| Cobertura | Evidencia |
| --- | --- |
| Brief normalizado, narrativa global, orden y texto literal, IDs en revisiones | [Pruebas de T00–T03](../../../tests/test_narration_cp02.py) |
| ChatGPT simulado en un único turno, selección explícita de Codex y cero llamadas en MANUAL/TEMPLATE | [Pruebas del Context Builder](../../../workers/creative/test/context.test.ts) |
| Afirmación de usuario sin respaldo, cálculo y fecha comprobados, contradicción con guion intacto, clasificación de hipótesis y bloqueo antes de voz | [Pruebas de Claims Ledger](../../../tests/test_narration_cp02.py) |
| Síntesis antes de preparar y alinear, reloj global por escena, tiempos nulos, subtítulos deshabilitados y un único ajuste acústico | [Pruebas del reloj de Audio](../../../tests/test_narration_cp02.py) |
| Persistencia de T00–T03, reintento y bloqueo de composición con registro contradictorio | [Integración de Production](../../../tests/test_production_integration.py) |
| Contratos canónicos y modelos derivados en Python y TypeScript | [Casos válidos](../../../contracts/fixtures/valid.json) · [Casos inválidos](../../../contracts/fixtures/invalid.json) |

`pnpm check` completó lint, arquitectura, tipos, 157 pruebas Python, 126 pruebas TypeScript y el build. `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` confirmaron los derivados. Se verificaron el tamaño y el SHA-256 de cada archivo enlazado por los manifiestos de la muestra. Los dos diagramas Mermaid se analizaron y renderizaron como SVG en Chromium. La suite aislada de PostgreSQL y RabbitMQ desechables de `compose.test.yaml` pasó 17 pruebas con `-Studio`. Playwright ejecutó siete flujos de Studio y omitió tres flujos de modo vivo.

## Reproducción

Desde la raíz del repositorio en PowerShell, con la caché de modelos local preparada.

```powershell
pnpm --filter @apve/contracts run check
pnpm openapi:check
pnpm check

$env:APVE_INTERNAL_TOKEN = [guid]::NewGuid().ToString('N')
& backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio

$env:PYTHONPATH = (Resolve-Path backend/src).Path
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$output = Join-Path 'var/evidence/cp-02' ('reproduction-' + [guid]::NewGuid())
& .apve/audio-venv/Scripts/python.exe backend/docs/audits/cp-02/evidence/run_audio_evidence.py --output $output
```

## Validación operativa de Asistido 1.3.0

`pnpm check` completó lint, arquitectura, tipos, 171 pruebas Python, 137 pruebas TypeScript y la compilación de Studio y backend. Pasaron la comprobación de contratos y OpenAPI y nueve casos desechables de PostgreSQL y RabbitMQ que cubren orden editorial, bloqueo factual, recuperación controlada, proveedores y continuidad histórica. La prueba del worker confirmó que la duración e intervalos de T03 llegan al contexto de composición sin estimación previa de tokens.

Se reconstruyeron y desplegaron API, Audio, Creative y Studio mediante Compose, con colas y leases libres antes del corte. Los siete servicios quedaron saludables. En Studio operativo se verificaron los envíos de un brief con dos nichos y de otro en Automático. La API releyó las producciones `d75857a6-63b1-4955-aa45-3af51ffdf247` y `deb16466-7173-4bba-8a81-3c6dc23b286a` con las selecciones esperadas. Las huellas calculadas para las ocho producciones anteriores y sus 88 artefactos coincidieron antes y después del despliegue. No se necesitó una migración de PostgreSQL.
