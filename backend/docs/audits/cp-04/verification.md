# Verificación de CP-04

La evaluación usó PostgreSQL y RabbitMQ desechables de `compose.test.yaml`. Todos los turnos creativos fueron simulados. T08 y la resincronización T07 funcionaron con presupuesto de proveedor cero. Los controles de acceso del worker real permanecieron activos.

| Criterio | Evidencia |
| --- | --- |
| Identidad de revisión y hash del contenido | El ensamblador reprodujo el mismo resultado al cambiar el orden de lectura. Un cambio exclusivo de fecha de ejecución conservó el hash lógico. Una versión de plan incompatible bloqueó el ensamblaje. [Pruebas](../../../tests/test_creative_assembly.py) |
| Narrativa, evidencia y cobertura | El plan conserva texto literal, escenas, datasets y NarrativeLayout. Los planes publicados en esta evidencia declaran 1/1 y 3/3 requisitos cubiertos con referencias válidas. [Plan de Production](evidence/creative-plan.json) · [Cobertura](evidence/coverage.json) · [Plan con voz](evidence/measured-assembly.json) |
| Diagnóstico, reinicio, duplicados y resultados obsoletos | Un hueco introducido en T07 bloqueó T08. Se cerró y reabrió la API sobre el mismo almacenamiento. El reintento creó únicamente T07 y T08 en revisión 2, con los documentos T00–T06 intactos. Los mensajes duplicados y recibos obsoletos se probaron con Inbox y fencing. [Trazas](evidence/recovery.json) · [Integración](../../../tests/test_production_integration.py) |
| Cambios efectivos | Una modificación de cámara deja intactos T01–T03 y obliga a sincronizar de nuevo. Editar un guion literal invalida sus descendientes. Cambiar dirección global afecta T04–T08. [Pruebas](../../../tests/test_creative_assembly.py) |
| Compiler, render y Quality | La API aprobó el plan recuperado, recompiló bajo el Registry aprobado y atravesó preview, render final y ambas validaciones multimedia. El Brain final registra sus referencias. [DSL](evidence/compiled.json) · [Quality final](evidence/quality-final.json) · [Creative Brain](evidence/CREATIVE_BRAIN.md) |
| Voz medida | El ensamblador recibió la pista de CP-02 y conservó su SHA-256. El último shot cubre la cola medida de voz que queda después del último intervalo de palabra. [DSL con voz](evidence/measured-compiled.json) · [Quality con voz](evidence/quality-measured-preview.json) |
| Modos, acceso y cuota | Las pruebas existentes recorren MANUAL y TEMPLATE sin LLM. Los resultados de sesión o cuota bloqueados preservan el proveedor seleccionado. [Integración de Production](../../../tests/test_production_integration.py) · [Dobles de proveedores](../../../workers/creative/test/providers.test.ts) |

## Renders locales

| Archivo | Perfil medido | Resultado técnico |
| --- | --- | --- |
| [Final de Production](evidence/final.mp4) | 60 frames, 30 FPS, 1080 × 1920, 2,005 s de contenedor | `passed` |
| [Vista previa de Production](evidence/preview.mp4) | 60 frames, 30 FPS, 540 × 960 | `passed` |
| [Vista previa con la voz medida de CP-02](evidence/measured-preview.mp4) | 254 frames, 30 FPS, 540 × 960, 8,469 s de contenedor | `passed`, con tres muestras de audibilidad y pico RMS muestreado de −20,68 dBFS |

Los controles multimedia verificaron decodificación, dimensiones, FPS y duración. La valoración semántica y perceptual permanece pendiente. La ejecución narrada es local y la producción aislada de API conserva el bloqueo de audio vigente.

## Verificaciones ejecutadas

- `pnpm check` completó lint, arquitectura, tipos, 165 pruebas Python, 130 pruebas TypeScript y el build de Studio y del paquete Python. Se volvieron a verificar el worker creativo y Pyright tras los ajustes finales.
- `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` verificaron los derivados.
- La integración aislada con `-Studio` aprobó 18 pruebas. Playwright aprobó siete flujos de Studio y omitió tres flujos de modo vivo.
- Los dos diagramas Mermaid pasaron el parseo y renderizado a SVG en Chromium. Se verificó que el Creative Brain final referencia el artefacto evaluado por Quality.

## Reproducción

```powershell
pnpm check
pnpm openapi:check
pnpm --filter @apve/contracts run check

$env:APVE_INTERNAL_TOKEN = [guid]::NewGuid().ToString('N')
$env:APVE_CP04_EVIDENCE = Join-Path (Get-Location) ('var/evidence/cp-04/reproduction-' + [guid]::NewGuid())
& backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio

$env:APVE_CP04_MEASURED_EVIDENCE = $env:APVE_CP04_EVIDENCE
uv run --project backend pytest backend/tests/test_creative_assembly.py -q

$dsl = Join-Path $env:APVE_CP04_EVIDENCE 'measured-compiled.json'
$timeline = Get-Content -Raw -LiteralPath $dsl | ConvertFrom-Json
$media = @{}
foreach ($track in $timeline.tracks | Where-Object kind -eq 'audio') {
    foreach ($clip in $track.clips) {
        $voice = $clip.audio.artifact
        $media[$voice.id] = (Resolve-Path (Join-Path 'backend/docs/audits/cp-02/evidence' $voice.uri)).Path
    }
}
$map = Join-Path $env:APVE_CP04_EVIDENCE 'media.json'
$media | ConvertTo-Json -Compress | Set-Content -LiteralPath $map -Encoding utf8NoBOM
pnpm --filter @apve/render-worker run render render $dsl (Join-Path $env:APVE_CP04_EVIDENCE 'measured-preview.mp4') --media $map --scale 0.5 --browser 'C:/Program Files/Google/Chrome/Application/chrome.exe'
```

El render usa la instalación local de Chrome y Remotion. Los resultados de un proveedor autenticado y la ampliación de la ruta controlada con audio requieren una revisión posterior.
