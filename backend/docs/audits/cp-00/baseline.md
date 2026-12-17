# CP-00 · Manifiesto de referencia monolítica

| Campo | Valor |
| --- | --- |
| Fecha de corte | 13 de diciembre de 2026, Lima |
| Ruta congelada | `creative.plan`, tanto la materialización de workflow 1.2.0 sin `creativeSettings` como la compatibilidad de trabajos antiguos con `legacyWorkflow`. |
| Revisión Git | Indisponible. `git rev-parse --verify HEAD` y `git status --short --branch` fallaron porque la copia local carece de metadatos Git. |
| Estado del árbol | Indeterminado respecto de Git. Se preservaron los bytes presentes de los 282 archivos fuente incluidos, con las diferencias locales que pudieran contener. |
| Referencia aislable | [baseline-source.zip](baseline-source.zip), SHA-256 `77b207d497114dff84b223b54e703b55e80f547d1c338e4d4f19dd4703d2258c`. El índice `CP-00-SHA256.json` enumera y fija los bytes de cada ruta. Verificar el hash del ZIP antes de extraer. |
| Alcance excluido del archivo | Credenciales, `.env`, sesiones y homes de proveedores, bases, colas, salidas históricas de medios, modelos binarios, dependencias instaladas y cachés. La evidencia histórica se referencia por ruta y hash. La plantilla `.env.example` y archivos Compose sí pertenecen a la fuente capturada. |
| Texto y contexto | `plan.ts`, `narrative.ts`, `worker.ts`, `skills.ts`, `structured.ts`, `provider.ts` y `backend/skills` están en el ZIP. El reporte simulado de la copia restaurada conserva los prompts explícitos y JSON sanitizados, hashes de los esquemas estrictos y las skills observadas en workspace. SHA-256 del reporte `6a50f60b10eea56b9f7e3304fc5b25e045309b85ff62a489a904927e4ccf2535`. Los archivos de contexto implícito de Codex quedan descritos por el código congelado. [Reporte simulado](simulated-report.json) |

## Versiones, configuración y contratos

| Área | Referencia reproducible |
| --- | --- |
| Toolchain observado | Node.js `24.12.0`, pnpm `11.28.4`, Python `3.12.10`, uv `0.13.10`, FFmpeg `8.1.1` y Docker Engine `29.2.0`. Lockfiles [pnpm](../../../../pnpm-lock.yaml) y [uv](../../../uv.lock) fijados por el ZIP. |
| Adaptadores creativos | `@openai/codex` y `@openai/codex-sdk` `0.172.0`, AJV `8.20.0`. Método oficial de sesión ChatGPT para Codex y adaptador HTTP para narrativa ChatGPT. El modelo y el esfuerzo pueden venir de selección persistida o configuración, y Codex puede usar el modelo predeterminado del SDK. Modelo efectivo de cualquier producción histórica no corroborado. El harness usa recibos del doble `cp-00-fixture`. [Dependencias](../../../workers/creative/package.json) · [Opciones](../../../workers/creative/src/provider.ts#L66) |
| Configuración reproducible de producción | Workflow actual `1.2.0`, compatibilidad `1.0.0`, `REVIEW_REQUIRED` por defecto en Asistido y `CONTINUOUS` opcional. Defaults de fuentes/Compose para Asistido secuencial `CODEX_SDK`, 120 s por turno y concurrencia 1. Presupuesto por defecto de Asistido monolítico `2` llamadas, `1` reparación, `8.000` tokens objetivo, `7.500` por contexto, `12` candidatos y `240` s. Secuencial `3`, `1`, `24.000`, `14.000`, `12` y `360` s respectivamente. El consumidor local admite concurrencia configurable 1–4 y el presupuesto limita el trabajo por producción. La inspección de la configuración local se limitó a parámetros no sensibles, con API `8000` y AMQP `5672` declarados. Las selecciones y valores efectivos de producciones persistidas quedan fuera de esta referencia. [Presupuesto](../../../src/apve/modules/intelligence/domain/budget.py) · [Compose backend](../../../../compose.backend.yaml) · [Plantilla de entorno](../../../../.env.example) |
| Infraestructura y render | Estado persistido en PostgreSQL, migraciones hasta `0008_creative_narratives`, RabbitMQ `4.2.9-management`, PostgreSQL desechable `18.7-alpine3.23`. Next `16.4.6`, React `19.2.4`, Three.js `0.187.0`, Remotion `4.0.547`. FastAPI `0.165.0`, SQLAlchemy `2.0.58`, psycopg `3.3.9`. Compilación estándar `1080 × 1920`, 30 FPS, semilla `14`, H.264/AAC. [Migraciones](../../../migrations/versions) · [Compose aislado](../../../../compose.test.yaml) · [Render worker](../../../workers/rendering/package.json) · [Compilador](../../../packages/scene-compiler/src/index.ts#L170) |
| Audio y modelos locales | Piper `1.8.0`, WhisperX `3.8.6`. Los artefactos de voces, alineación CTC `wav2vec2-large-xlsr-53-spanish` (`96d7e9b4e4a78af515a3c6d3cee7c0826045d276`) y ASR `whisper-small-ct2` (`536b0662742c02347bc0e980a01041f333bce120`) tienen revisiones y hashes declarados. El harness usa `audioMode=none`. [Pins y huellas](../../../src/apve/modules/audio/models.py) · [Extras de Python](../../../pyproject.toml) |
| Catálogo y recursos | Builtin Registry contiene 46 manifiestos aprobados, todos `1.0.0`, con snapshot `registry-1cd9761bc678deff1bcb973ad1afdc45a7af88be3c054f5c2367cd3f205b55ee`. Declara por separado `interface.notification-banner@1.1.0` como candidato. Plantillas históricas, narradas `2.0.0` y parametrizadas `3.0.0` se preservan en sus implementaciones y fixtures de entrada. Para producción el registro congela las versiones utilizadas y sus dependencias. El harness fija una selección aprobada por caso, valida el DSL contra el snapshot incorporado y registra su ID. [Builtin Registry](../../../src/apve/modules/registry/builtin_resources.json) · [Catálogo ejecutable](../../../packages/component-registry/src/catalog.ts) · [Plantillas](../../../src/apve/modules/registry/application/templates.py) |
| Contratos utilizados | Fuentes JSON Schema para `ProductionBrief`, `CreativeNarrative`, `CreativePlan`, `NarrativeLayout`, `SceneRequirement`, `Dataset`, `ResourceManifest`, `RegistrySnapshot`, `CompiledVideoDSL`, `RenderManifest`, `AudioManifest`, `WordAlignment`, `CaptionTrack`, `QualityReport`, `ProductionJob`, `JobResult`, `ProductionEvent`, `MessageEnvelope` y `UsageReport`. La referencia conserva las fuentes, derivados Python/TypeScript y OpenAPI. [Fuentes](../../../contracts/schemas) · [Derivados TypeScript](../../../contracts/generated) · [OpenAPI](../../../contracts/openapi.json) |

| Archivo de entrada | SHA-256 |
| --- | --- |
| `pnpm-lock.yaml` | `341e0bcfc7d014042ef0a6d0a926a0ddea7f1a27517758d6ef44cf2746b4b7e1` |
| `backend/uv.lock` | `a4c0801a1ce75c129c9a299c2fbcad453aa03575d3b9efa59c2345648e3b1b6d` |
| `backend/skills/index.json` | `f17d04fce010c247eeaf892f519f77d448527b1e57c114a2ffd295753360426d` |
| `backend/src/apve/modules/registry/builtin_resources.json` | `428a306e1bfa12cf56f5b42f847956997f771d3d7a740846d0d1df1e8221986c` |

## Evidencia histórica disponible

| Evidencia | Medida y límite observados en los artefactos existentes |
| --- | --- |
| Render manual de tres videos | 80, 70 y 90 s de video. 117,0 s, 99,5 s y 149,4 s de render en el host histórico, respectivamente. Los metadatos de FFprobe verifican H.264/AAC y las duraciones. Las mediciones de tiempo provienen del registro histórico de Generator. [Benchmark](../../benchmarks/generator.md#render-manual) · [Tecnología](../../../examples/results/technology-motion.ffprobe.json) · [Negocio](../../../examples/results/business-automation.ffprobe.json) · [Datos](../../../examples/results/3d-data-storytelling.ffprobe.json) |
| API aislada | 120 respuestas válidas, mediana 587,99 ms, p95 1.009,67 ms y 8 consultas concurrentes. SHA-256 `a576711e358abbf942237da523ff7a06e4d9df78d34e8d84419389eb454414cd`. Mide lecturas, fuera del recorrido creativo. [Resultado JSON](../../../examples/results/api-load.json) |
| Audio y calidad local | Ejemplo de ancla al frame 62, 199 fotogramas totales, video de 6,635 s y QualityReport `passed`. SHA-256 del JSON `a1b53908e2aef8564eabf1d40793777a533529700fce5157a4deee925b379f1c`. Las marcas del piloto cuantifican error de cuantización, con error acústico pendiente de comparación humana anotada. [QualityReport](../../../examples/results/narrated-word-anchor.quality.json) · [Benchmark de audio](../../benchmarks/audio.md) |
| Comparaciones narrativas y de proveedores | F04 conserva el caso 35/29 kWh y fuente controlada con proveedor simulado, SHA-256 `605ad50152dd2f7f536d7714d5068962618b5ac74196fc57c60a0e0f6246ad77`. F07 conserva esquemas y contextos simulados, SHA-256 `d9e624fdda4ffd17a2ca7bff58b0089a378699c5aad33e373272e89779a0f8fe`. [F04 JSON](../production-workflow/evidence/06-narrative-comparison.json) · [F07 fixture](../production-workflow/evidence/creative-provider-fixture.json) |
| Verificación de estados | TLC histórico registra 47.515 estados distintos y profundidad 53 para un modelo acotado de recuperación y publicación. SHA-256 `fec00843e8f0ebe94567afaef28f82f3e1032469730bd7a218c1da4899b1a863`. [Informe TLC](../../../verification/formal/tlc-report.txt) |
| Monolítica con proveedor real | No se localizaron en la evidencia no sensible resultados creativos completos verificables con modelo y sesión, tokens, latencia, reparaciones o control de gasto. Los documentos históricos registran bloqueo por sesión o reservas en cero. Los datos de pruebas aisladas y del harness son simulados en lo creativo. [Registro de fases](../../architecture/progress.md) · [Informe de proveedores](../production-workflow/07-creative-providers.md#validación) |

## Restauración aislada

Desde la raíz de APVE, la receta comprueba el hash, extrae en un directorio temporal nuevo y agrega únicamente el harness fuera de la fuente congelada. `pnpm bootstrap` instala las versiones fijadas del proyecto. Los comandos `pnpm install --offline --frozen-lockfile` y `python -m uv sync --project backend --offline --locked` permiten usar el caché local cuando esté disponible. Si la extracción cambia de volumen en Windows, `pnpm store path` desde el workspace original identifica la caché. Pasa su directorio padre como `--store-dir` al `pnpm install` de la copia aislada.

```powershell
$snapshot = 'backend/docs/audits/cp-00/baseline-source.zip'
$expected = '77b207d497114dff84b223b54e703b55e80f547d1c338e4d4f19dd4703d2258c'
if ((Get-FileHash -LiteralPath $snapshot).Hash.ToLowerInvariant() -ne $expected) { throw 'SHA-256 inesperado' }
python backend/docs/audits/cp-00/snapshot.py $snapshot --verify
if ($LASTEXITCODE -ne 0) { throw 'La verificación del índice falló' }
$isolatedDir = Join-Path ([IO.Path]::GetTempPath()) ('apve-cp00-' + [guid]::NewGuid())
Expand-Archive -LiteralPath $snapshot -DestinationPath $isolatedDir
$harnessDir = Join-Path $isolatedDir 'backend/workers/creative/benchmark'
Copy-Item -LiteralPath 'backend/workers/creative/benchmark' -Destination $harnessDir -Recurse
Push-Location -LiteralPath $isolatedDir
try {
    pnpm bootstrap
    if ($LASTEXITCODE -ne 0) { throw 'Bootstrap falló' }
    pnpm --filter @apve/creative-worker exec tsx benchmark/run.ts --out (Join-Path $isolatedDir 'simulated.json')
    if ($LASTEXITCODE -ne 0) { throw 'La evaluación simulada falló' }
} finally { Pop-Location }
```

La futura ejecución de CP-05 necesita decidir versión y esfuerzo del modelo y usar credenciales, servicios y almacenamiento dedicados. Las versiones declaradas permiten preparar el entorno y comparar el código con el snapshot. El estado de una cuenta remota, los artefactos de una producción real y una revisión Git identificable requieren evidencia adicional. Si se vuelve imprescindible una referencia Git, hará falta una copia con historial y autorización antes de crear un commit o tag. El ZIP cubre la referencia local equivalente de CP-00.
