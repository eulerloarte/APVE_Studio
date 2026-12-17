# Harness de evaluación CP-00

Desde la raíz de APVE, después de `pnpm bootstrap`, ejecuta ambos caminos con dobles en memoria. El runner usa Node/tsx y el Python del entorno `backend/.venv` para invocar el handoff determinista de Production. Se ejecuta sin FastAPI, RabbitMQ, PostgreSQL, credenciales ni binarios del proveedor. El presupuesto real es cero y el CLI carece de opción para cambiarlo.

```powershell
pnpm --filter @apve/creative-worker exec tsx benchmark/run.ts --out (Join-Path $env:TEMP 'apve-cp00-results.json')
pnpm --filter @apve/creative-worker exec tsc -p benchmark/tsconfig.json
```

`--out` crea un JSON nuevo y rechaza sobrescribir un archivo existente. Al omitirlo devuelve JSON por stdout. `--case` selecciona un identificador de [cases.json](cases.json). `--max-calls` reduce el límite simulado de 3 por ruta a un valor entre 0 y 3. El caso de presupuesto cero exporta `CREATIVE_BUDGET_EXHAUSTED` y termina con código 1 en ambas rutas. Cualquier fallo o divergencia de duración/cobertura también devuelve 1. Un resultado coincidente y válido devuelve 0.

```powershell
pnpm --filter @apve/creative-worker exec tsx benchmark/run.ts --case historia-tecnologica --max-calls 0
```

## Casos y medidas

| Caso | Fuente controlada | Cobertura esperada |
| --- | --- | --- |
| Historia tecnológica | [Registro de fases](../../../docs/architecture/progress.md) | Cronología de la evolución local de APVE. |
| Emprendimiento | [Ejemplo de oficina](../../../examples/business-automation.json) | Contexto 3D, tarjeta de propuesta y una reparación localizada inducida. |
| Programación | [Ejemplo de terminal](../../../examples/terminal-reuse.json) | Editor y terminal con guion literal. La ruta secuencial usa el camino determinista de guion definitivo. |
| Inteligencia artificial | [Fase de proveedores](../../../docs/audits/production-workflow/07-creative-providers.md) | Comparación de capacidades declaradas y personaje. |
| Visualización de datos | Tabla sintética versionada en `cases.json` | Gráfico 2D, filas, unidad y fuente conservadas. |
| Híbrido | Tabla sintética versionada en `cases.json` | Escena silenciosa, mundo 3D, personaje y barras 3D ligadas a datos. |

Los nombres anteriores identifican entradas de referencia. El benchmark secuencial adapta las etiquetas del protocolo a los [cuatro nichos de CP-01](../../../docs/audits/cp-01/README.md#tipologías-de-nicho) antes de generar las propuestas de los fixtures.

Cada ruta ejecuta `planProduction`. La secuencial también ejecuta `planNarrative` cuando hace falta y usa las funciones reales de resolución y ensamblado. El runner valida salidas del doble mediante los mismos codecs, materializa el plan con el handoff real y llama a `compilePlan`. Las llamadas simuladas registran operación, candidatos, tokens estimados y reportados, latencia local y reparaciones. Los tokens reportados simulan un recibo, con `null` deliberado en reparación. La latencia mide la llamada local e instrumentación. El informe incluye estados de contratos, huellas de plan y DSL, versión de catálogo, presencia del componente esperado, bindings y duración.

Las entradas se cargan del fixture versionado y la salida del doble es deliberadamente controlada. La carga se limita a los seis fixtures. El prompt que recibe el doble se separa en instrucciones y contexto JSON sanitizado, con redacción adicional de campos y patrones de credenciales y un hash de su esquema. El informe enumera las skills efectivamente preparadas mediante el selector real. El presupuesto simulado controla llamadas, reparaciones, tiempo, concurrencia, contexto y candidatos antes de invocar el doble. La integración de la reserva SQL se verifica por separado con las pruebas aisladas de APVE.

El catálogo del harness consiste en manifiestos incorporados y aprobados fijados a cada caso. Los candidatos en producción pasan además por el Creative Router y el registro persistido. El snapshot del harness es el incorporado que usa `compilePlan` local, y en producción Registry lo acota a las referencias y dependencias usadas. Las medidas comparan el contrato y la cobertura del DSL. Calidad narrativa, render, audio, coste y latencia remota quedan fuera de esta ejecución. La [referencia congelada](../../../docs/audits/cp-00/baseline.md) explica cómo repetir la simulación en una copia aislada antes de CP-05.
