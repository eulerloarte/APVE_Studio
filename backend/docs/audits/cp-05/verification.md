# Verificación de CP-05

## Referencia histórica

La restauración se hizo en una copia de trabajo aislada, hoy en `var/work/cp-05/baseline/`. Se cotejaron 282 entradas y la huella del ZIP antes de instalar desde las cachés con pnpm y uv en modo offline. Se comprobó el índice de fuente otra vez antes de copiar el overlay de instrumentación para la comparación. Las fuentes preservadas y el checkout activo no sirvieron como directorios de salida.

El informe de los seis casos y doce recorridos coincide con el publicado en CP-00 al omitir solo los tiempos de ejecución local.

[Referencia CP-00](../cp-00/baseline.md) · [Informe B01](evidence/b01.json) · [Cotejo con el informe histórico](evidence/b01-verification.json)

## Evidencia de la matriz

B02 ejecutó 36 simulaciones y reutilizó las cuatro del piloto. B03 ejecutó 18 simulaciones adicionales. Las tres condiciones completaron 18 de 18 casos y repeticiones válidos, con 39 de 39 requisitos obligatorios cubiertos por condición. Cada condición registró tres reparaciones controladas de BC02 y cero reintentos. En los artefactos aceptados hubo cero recursos inexistentes, referencias inválidas o modificaciones del guion literal. Cada DSL planificó 24 segundos exactos. El presupuesto real utilizado fue cero.

[Métricas de las 54 ejecuciones](evidence/comparison.json) · [Piloto de cuatro ejecuciones](evidence/pilot.json) · [Planes, DSL, artefactos y trazas por repetición](evidence/matrix.zip)

### B02 · Recorrido secuencial frente al monolítico

Las celdas muestran la mediana y el rango mínimo–máximo. El delta es la mediana de las diferencias de pares del mismo caso y repetición. Las diferencias porcentuales se calculan sobre cada par con denominador distinto de cero.

| Métrica | Monolítica | Secuencial | Delta pareado |
| --- | ---: | ---: | ---: |
| Tokens estimados del contexto | 4 191,5 [3 816–7 644] | 9 923 [7 082–13 596] | +5 297,5 · +132,36 % |
| Bytes de prompt y esquema | 9 440 [8 707–16 662] | 29 764,5 [21 245–40 784] | +20 324,5 · +206,92 % |
| Llamadas simuladas | 1 [1–2] | 4 [3–5] | +3 · +300 % |
| Planificación local, ms | 129,76 [78,25–389,14] | 607,34 [364,93–4 025,65] | +489 · +421,28 % |

Los recibos completos aportan 15 pares de totales sintéticos con medianas de 165 y 660 tokens. Las tres repeticiones de BC02 quedan nulas por el recibo ausente en la reparación. La ruta secuencial reparte narrativa, dirección, composición y selección en llamadas acotadas independientes. El JSON de cada repetición identifica los prompts a través de sus huellas y tamaños, los contratos, las skills resueltas, las versiones y las latencias por tarea. La latencia separa la inicialización del puente Python por lote. Los umbrales propuestos de tokens reales y latencia de proveedor requieren otra medición. Como señales locales, la estimación de contexto y el tiempo de B02 superaron las tolerancias numéricas propuestas.

El estimador histórico cuenta también los bytes del paquete de skills externo al prompt en la planificación monolítica. Los bytes de prompt y esquema se miden igual en ambas rutas. El trabajo de Python y las validaciones de cada recorrido forman parte de los tiempos locales. [Detalles por llamada y tarea](evidence/matrix.zip)

### B03 · Selección de la proyección por tamaño

El primer ensayo aplicó el contexto de escena compartido para todos los envelopes elegibles. Solo BC06 redujo tamaño y la diferencia mediana fue de +17 bytes. En el ajuste final cada lote conserva la proyección de menor tamaño entre la completa, la compacta por shot y la compartida por escena. La proyección compacta quita copias de las restricciones globales que ya viajan en el envelope. La compartida incluye una copia de los datos comunes de la escena para los shots agrupados. Las restricciones propias del shot, la selección de skills, las versiones de recursos y la autoridad del envelope se conservaron.

| Métrica | B03 secuencial | Delta pareado frente a B02 secuencial |
| --- | ---: | ---: |
| Tokens estimados del contexto | 9 889,5 [7 049–13 516] | −33,5 [−80 a −33] · −0,38 % |
| Bytes de prompt y esquema | 29 664,5 [21 145–40 540] | −100 [−244 a −100] · −0,38 % |
| Llamadas simuladas | 4 [3–5] | 0 |
| Planificación local, ms | 1 414,78 [676,61–10 085,77] | +777 [50–6 794] · +97,83 % |

Los 18 pares conservaron los hashes de plan, DSL y ensamblaje y la cobertura completa. BC06 logró la mayor reducción, con 244 bytes menos por producción. Frente a B02 monolítico, B03 retuvo tres llamadas adicionales por producción como mediana y un contexto estimado un 131,52 % mayor en diferencias pareadas. La diferencia mediana de su mayor envelope por producción fue de −1 170 bytes. La optimización reduce contexto repetido en T06, con una mejora pequeña sobre el volumen secuencial completo.

En B02 secuencial, T08, que incluye ensamblaje y compilación, representó una mediana del 69,7 % del tiempo por ejecución. Los tiempos de B03 coincidieron con comprobaciones y renders locales. Se conservan como observaciones de esa ejecución, con el tráfico remoto en cero. La matriz registró cero reutilizaciones de checkpoints creativos entre casos o repeticiones. La recuperación dentro de una producción tiene evidencia independiente en el recorrido T07 de CP-04. La selección de skills, la resolución determinista, la selección de recetas y las reparaciones acotadas se conservaron como parte de la comparación. La caché reportada y las diferencias de prefijos ante un proveedor quedan pendientes de una medición autorizada. [Primer ensayo B03](evidence/b03-first-trial.json) · [Recuperación T07](../cp-04/verification.md)

Después de terminar el render y las comprobaciones, se repitieron BC03 y BC06 en cuatro lotes alternados, estándar, optimizado, optimizado y estándar. En esos cuatro pares, la variante optimizada registró una diferencia mediana de +78,08 ms en planificación (+2,83 %, rango −10,80 % a +23,99 %) y de +7,72 ms en T06. Los hashes volvieron a coincidir. Este diagnóstico local no establece una mejora de latencia ni reemplaza la matriz. [Diagnóstico local de tiempos](evidence/local-timing-check.json)

### Renders del piloto

Se renderizaron las cuatro vistas previas a 540 × 960, el 50 % de escala, 30 FPS y concurrencia uno. Quality marcó las cuatro como `passed` y midió H.264, 720 fotogramas y 24 s en cada archivo. Se comprobaron sus hashes y se extrajeron tres fotogramas por muestra. En BC03 los dos archivos de video fueron idénticos por SHA-256. El render duró entre 95,82 y 111,07 s. El subtotal observado de planificación, compilación, render y Quality fue de 98,23 a 114,85 s. El subtotal omite colas, aprobación, entrega y síntesis de voz. El tiempo total de producción queda nulo por ejecución. [Métricas y medios del piloto](evidence/blind/evaluation.json) · [Revisión parcial de fotogramas](rubrica.md)

## Criterios y transición

| Criterio propuesto | Evidencia y estado |
| --- | --- |
| Recursos inexistentes, referencias inválidas y cambios del guion literal igual a cero | Cumplido en el alcance simulado. Los nueve recorridos con el guion literal de BC03 lo preservaron. |
| Cobertura obligatoria al 100 % y duración a ±1 s | Cumplido en los 54 DSL. Los cuatro medios del piloto también midieron 24 s. |
| Inferencias en MANUAL y TEMPLATE igual a cero | Verificado en la suite aislada de regresión. |
| Regresiones funcionales críticas igual a cero | Sin regresiones observadas en las suites locales y la muestra controlada. La transición operativa sigue pendiente. |
| Calidad cinematográfica de al menos 80/100 y no inferior a la referencia | Pendiente. Quality de vistas previas pasó 4/4. La rúbrica conserva las observaciones ciegas y deja la nota completa pendiente. |
| Aumento de tokens reportados de hasta 15 % y planificación de hasta 25 % | Pendiente en condiciones reales. Las estimaciones y los tiempos de B02 superaron las tolerancias numéricas en el recorrido local. |
| Compatibilidad de trabajos en curso, activación y retirada | La integración desechable aporta evidencia de recuperación y de continuidad histórica. El drenaje operativo, la activación y la retirada están bloqueados. |

[Protocolo y estado de aprobación](experiment.json) · [Migración y reversión](migration.md)

## Verificaciones del repositorio

| Comprobación | Resultado |
| --- | --- |
| `pnpm check` | Pasó lint, arquitectura, tipos, pruebas y compilación. Pasaron 167 pruebas Python y 41 del worker creativo. |
| `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` | Pasaron los contratos derivados y OpenAPI. |
| `pnpm --filter @apve/creative-worker exec tsc -p benchmark/tsconfig.json` | Pasó el chequeo de tipos del harness. |
| `backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1` | 17 pruebas pasaron con PostgreSQL y RabbitMQ desechables. La prueba de navegador de Studio se omitió en la ejecución estándar sin `-Studio`. Los contenedores y su red se retiraron al terminar. |
| `cp05.py --live` sin manifiesto | Código de salida 1 antes de crear el directorio de resultados. Las pruebas del ledger cubren proveedor, vigencia, límites desconocidos, reservas y recibos. |
| ZIP de evidencia | 232 entradas verificadas. Los 54 informes finales y los 18 del primer ensayo B03 enlazan a sus artefactos. Los 116 archivos B02 de la variante final coinciden byte a byte con la matriz original. SHA-256 `e1052de1a47ed09c37121c5e883a95365dbb4f6b8731184517e67219b8011c01`. |

## Archivos de la fase

- `PLANS.md` registra el estado real y el límite de la fase.
- `backend/docs/audits/cp-05/` incorpora el protocolo, los informes, la rúbrica, el plan de transición y la evidencia exportada.
- `backend/workers/creative/benchmark/` actualiza `run.ts`, `trace.ts` y `handoff.py`. Agrega `bridge.ts`, `corpus.ts`, `checkpoints.py`, `sequential.ts`, `cp05.py`, `authorization.py`, `test_authorization.py` y `review.py`.
- `backend/workers/creative/src/` actualiza `cinematic-composition.ts`, `controlled-context.ts` y `context-envelope.ts` para medir y ensayar la proyección. `backend/workers/creative/test/context.test.ts` verifica su tamaño, referencias y autoridad.

Archivos eliminados en esta fase, ninguno. La fuente histórica sigue archivada en CP-00.

## Reproducción del alcance local

La receta de restauración de CP-00 se aplica al workspace aislado. Para comparar se necesita la copia aislada con las dependencias fijadas y un directorio de resultados nuevo.

En la copia histórica reubicada, ejecuta las herramientas Python con `backend/.venv/Scripts/python.exe -m <módulo>` desde la raíz de esa copia. Los ejecutables de consola generados al instalar el entorno apuntan a su directorio original. La receta siguiente instala un entorno nuevo para cada restauración.

```powershell
$archive = 'backend/docs/audits/cp-00/baseline-source.zip'
& backend/.venv/Scripts/python.exe backend/docs/audits/cp-00/snapshot.py $archive --verify
$baseline = Join-Path (Get-Location) ('var/work/cp-05/baseline/cp05-cp00-' + [guid]::NewGuid())
Expand-Archive -LiteralPath $archive -DestinationPath $baseline
$pnpmStore = Split-Path (pnpm store path)
Push-Location -LiteralPath $baseline
try {
    pnpm install --offline --frozen-lockfile --store-dir $pnpmStore
    python -m uv sync --project backend --offline --locked
} finally {
    Pop-Location
}

$matrix = Join-Path (Get-Location) ('var/evidence/cp-05/matrix-' + [guid]::NewGuid())
& backend/.venv/Scripts/python.exe backend/workers/creative/benchmark/cp05.py --baseline $baseline --out $matrix
& backend/.venv/Scripts/python.exe backend/workers/creative/benchmark/review.py --matrix $matrix --out (Join-Path $matrix 'blind') --scratch (Join-Path $matrix 'render-cache') --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe'
```

La receta de CP-00 permite reproducir B01 con su límite histórico. Para fijar B02 y repetir únicamente B03, pasa `--refine $matrix --out $nuevoDirectorio` al runner. El runner verifica el hash del protocolo, el catálogo y el corpus. Un resultado preexistente se conserva. Los nombres dentro del archivo de evidencia corresponden a los enlaces del JSON de comparación. Las escalas de la rúbrica proceden de la especificación inicial de CP-05 y sus celdas sin evaluar permanecen nulas.

Para repetir el diagnóstico de tiempo, desde `backend/workers/creative` ejecuta `node --import tsx benchmark/sequential.ts --protocol <ruta-de-experiment.json> --case programacion,hibrido --out <informe-nuevo>` para cada uno de los cuatro lotes. Agrega `--optimized` en el segundo y tercero. Empareja el primero con el segundo y el cuarto con el tercero. `elapsed.planningMs` excluye la inicialización de cada puente Python, que se registra en `bridgeStartupMs`.

La copia local de esa automatización está en `var/work/cp-05/cp05-timing-check.py`. Una repetición escribe en `var/evidence/cp-05/timing-check-*`. Los registros de comprobaciones locales están en `var/logs/cp-05/`.
