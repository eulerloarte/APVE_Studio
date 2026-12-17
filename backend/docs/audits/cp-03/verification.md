# CP-03 · Verificaciones y renders

La composición se evaluó con el modo controlado de CP-01. Los turnos creativos son simulados. El router Python, el registro incorporado, el compilador, Remotion, Three.js, Chrome y FFmpeg se ejecutaron localmente. Los tests de infraestructura usaron PostgreSQL y RabbitMQ desechables con `compose.test.yaml`. Inferencias reales ejecutadas, cero.

## Aceptación automatizada

| Criterio | Evidencia |
| --- | --- |
| T04 consume narrativa validada, preserva hechos y referencias | Los IDs de escena, requisitos y StoryBeats se cotejan contra el plan fijado. Se conserva la huella del original y cada afirmación del fixture mantiene beat y fuente. [Test cinematográfico](../../../workers/creative/test/cinematic.test.ts) · [Entradas y trazas](evidence/selection-and-budget.json) |
| Shots, identidad, acciones y continuidad | Los siete shots referencian su escena y dirección. Los cuatro shots de oficina conservan nombres, IDs y versiones de los dos personajes. La acción `Point` referencia un interlocutor y el beat de presentación. [Scene & Shot Plan](evidence/scene-shot-plan.json) |
| Granularidad y especialización | Una llamada T06 agrupa `exchange-1` a `exchange-4` en 4.920 tokens estimados. Diagrama y gráfico se planifican en lotes independientes de 2.473 y 2.877. T04 usa un turno global de 3.465 tokens. La variante de historia usa `interface.timeline` y la de emprendimiento conserva la interacción. [Lotes de ejecución](evidence/selection-and-budget.json) |
| A, B y C | La muestra usa B/A/B/B para oficina, terminal, diagrama y gráfico. La receta `template.technology@2.0.0` materializa el terminal y evita un turno T06 para esa escena. La variante de mapas genera `AssetRequest`, devuelve `BLOCKED_CAPABILITY` y no asigna un componente ficticio. El test verifica que una equivalencia requiere autorización y consume una sola redirección. [Asignaciones](evidence/resource-assignment-plan.json) · [Faltante](evidence/blocked-capability.json) · [Pruebas del router](../../../tests/test_registry.py) |
| T07 y límites temporales | El esquema rechaza fotogramas absolutos en la propuesta creativa. Se prueban Word IDs inválidos, ciclos entre acciones, cortes y cobertura de subtítulos. Una ancla inválida se corrige en su lote sin regenerar otros shots. La muestra medida resuelve `tecnologia-w5` en el fotograma 62 y preserva la huella del audio de entrada. [Caso con audio medido](evidence/measured-audio-reference.json) · [Tests de sincronización](../../../workers/creative/test/cinematic.test.ts) |
| Manual y Plantilla | Los tests comprueban que ambos modos devuelven el control antes de seleccionar o invocar un proveedor. Las verificaciones aisladas también recorren las rutas deterministas existentes. [Pruebas](../../../workers/creative/test/cinematic.test.ts) |

## Comandos ejecutados

| Comando | Resultado |
| --- | --- |
| `pnpm check` | Lint, restricciones arquitectónicas y tipos Python/TypeScript aprobados. 140 pruebas Python y 115 TypeScript aprobadas. Incluye 9 casos de CP-03 que usan el Registry Python y el compilador TypeScript reales. Studio y los paquetes Python se compilaron. |
| `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` | Derivados de los esquemas y OpenAPI vigentes. |
| `backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1` | 15 pruebas de integración aprobadas. Se omitió 1 caso dependiente de Studio. El proyecto de prueba se retiró al finalizar. |
| `pnpm --filter @apve/creative-worker exec tsx benchmark/run.ts --out <archivo-nuevo>` | Los 6 casos y 12 recorridos de CP-00 coincidieron con la referencia en prompts, skills, hashes de plan y DSL, y cobertura. La latencia local varió. |
| Diagramas Mermaid | El flujo de CP-03 y el diagrama de dependencias de `PLANS.md` pasaron el parseo y render local a SVG. |
| Render CLI `render` y `ffprobe` | Tres PNG de muestra y dos MP4. El fragmento de oficina contiene 60 fotogramas a 30 FPS y dura 2,005 s de contenedor. El fragmento narrado comprende los fotogramas 44–86, contiene 43 fotogramas a 30 FPS y dura 1,451 s. Ambos son H.264/AAC de 432 × 768 al 40 % de la resolución del DSL. |

| Artefacto renderizado | SHA-256 |
| --- | --- |
| [render-cuatro-shots.mp4](evidence/render-cuatro-shots.mp4) | `e40877d5b8cb63c8e887e6efbb9b34f3b3ab76bea24f21a71faadef31dc62de2` |
| [render-word-anchor.mp4](evidence/render-word-anchor.mp4) | `a7702fd390b093394f073d29b697264631adf01a7395d51d8b206ca9af7fbcf0` |

## Reproducción rápida

Desde la raíz de APVE, usando las dependencias del proyecto ya instaladas. El script lee el registro local y prepara la evidencia en un directorio nuevo. El render narrado reutiliza el WAV publicado en la evidencia anterior y el renderer lo verifica por SHA-256.

```powershell
$out = Join-Path ([IO.Path]::GetTempPath()) ('apve-cp03-' + [guid]::NewGuid())
pnpm --filter @apve/creative-worker exec tsx test/export-cinematic.ts $out
$browser = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
$cache = Join-Path $out 'render-cache'
$dsl = Join-Path $out 'synchronized-audiovisual-plan.dsl.json'
pnpm --filter @apve/render-worker run render render $dsl (Join-Path $out 'oficina.mp4') --range '0:59' --scale 0.4 --concurrency 1 --browser $browser --cache $cache
$reference = Get-Content -Raw -LiteralPath (Join-Path $out 'measured-audio-reference.json') | ConvertFrom-Json
$media = @{}
$media[$reference.media.id] = (Resolve-Path -LiteralPath 'backend/examples/results/narrated-word-anchor.wav').Path
$mediaMap = Join-Path $out 'media.json'
$media | ConvertTo-Json -Compress | Set-Content -LiteralPath $mediaMap -Encoding utf8NoBOM
$narrated = Join-Path $out 'measured-audio.dsl.json'
pnpm --filter @apve/render-worker run render render $narrated (Join-Path $out 'ancla.mp4') --range '44:86' --scale 0.4 --concurrency 1 --browser $browser --cache $cache --media $mediaMap
```

## Transferencia y bloqueos

- El contrato `cinematic-plan` y sus derivados describen los artefactos nuevos. El Creative Worker conserva el acceso normal a `creative.compose` y ofrece su entrada controlada para ejecutar T04–T07 a partir del `WorkInput` existente. Scene Compiler acepta el plan cinematográfico explícitamente, y el CLI permite pasarlo en una compilación o utilizar el DSL exportado.
- El router solo declara una capacidad disponible después de comprobar el manifiesto y sus dependencias. La muestra C conserva una solicitud independiente, sin revisión ni publicación automática. El estado y el ensamblaje de nuevos artefactos dentro de producciones persistidas quedan para CP-04.
- La ausencia de CP-02 bloquea la conexión con su Claims Ledger y la entrega de audio previo a composición como política de producción. La sincronización se verificó con la alineación ya registrada de APVE. El contraste con `MASTER_SPEC.md` y la extensión cinematográfica sigue pendiente. El acceso remoto y los resultados de modelos reales quedan fuera de la evidencia de CP-03.

CP-04 queda pendiente de inicio explícito.
