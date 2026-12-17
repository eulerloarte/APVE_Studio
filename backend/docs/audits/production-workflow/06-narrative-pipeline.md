# Segmentación y trazabilidad narrativa

## Causas y correcciones

| Punto inspeccionado | Causa observada | Corrección |
|---|---|---|
| Studio y Production Brief | Prompt y descripción usaban `narrativeDescription`. Guardar una voz podía eliminar `script` de las preferencias y del brief. | Studio usa `creativePrompt`, `narrativeDescription` y `script`. El formulario admite guion y descripción complementarios y conserva la tabla si se elige Datos como entrada principal. Cambiar la voz conserva el guion. |
| Creative Worker y `knownInputs` | La normalización colocaba el guion global en la primera escena. El resto perdía su asignación narrativa. | El trabajo creativo recibe fragmentos identificables. El mismo turno estructurado propone intención, referencias y pausas. El orquestador materializa el texto antes de guardar la revisión. |
| Plantillas | La rama histórica de `create_narrated_plan` sustituía la narración por un bloque. La parametrización 3.0 ya materializa narraciones por escena y conserva la revisión de origen. | El workflow vigente construye trazas a partir de los valores que la plantilla ya materializó. Los segmentos de plantilla y los manuales se procesan sin proveedor creativo. |
| Audio y reloj de escenas | El audio podía tomar directamente `brief.script`, perdiendo la correspondencia con las escenas. El objetivo del brief actuaba como límite de alineación. El compilador conocía las escenas y sus anclas, pero carecía de una fuente literal verificable. | La síntesis toma texto canónico por `scene.id`. Audio conserva el guion original como evidencia y usa las ventanas acústicas medidas. El compilador verifica el grafo antes de aplicar el reloj audiovisual existente. |
| Evidencia estadística de H8 | Un control técnico puede aprobar un video cuyos datos o cuya narración no corresponden al brief. | El plan conserva tablas, unidades y fuentes. Las comparaciones estructuradas apuntan a columnas y filas y el compilador comprueba que su dirección coincida con los valores. |

Se contrastó la implementación con H4 y H8, los diagramas de la auditoría, el ADR de contratos y las dos fases previas. `MASTER_SPEC.md` y la extensión cinematográfica no estaban disponibles en el workspace. Queda pendiente contrastar esta fase con ambos documentos. [Auditoría](README.md) · [ADR de contratos y render](../../adr/002-contratos-y-render.md) · [Enrutamiento y disponibilidad](04-production-readiness.md) · [Plantillas parametrizadas](05-template-parameterization.md)

## Contrato y recorrido

| Entrada | Fuente, derivación y precedencia |
|---|---|
| Prompt | Fuente literal de intención. El objetivo explícito viaja en su propio campo. Asistido puede proponer conceptos, propósito y decisiones pendientes en `intent`. Manual utiliza el plan aportado. |
| Descripción | Fuente literal de instrucciones, secuencia y acontecimientos. Las escenas pueden señalarla por referencia. Las restricciones explícitas del brief se trasladan a los requisitos. |
| Guion | `script` es la fuente oficial cuando existe. Las narraciones manuales por escena pueden fijar las fronteras si cubren el texto en el mismo orden. La comparación de fronteras colapsa únicamente espacios en blanco. La concatenación final debe reconstruir el original carácter por carácter, incluidos saltos y puntuación. Sin guion global, el texto de cada escena es su propia fuente. |
| Datos estadísticos | `Dataset` sigue siendo la fuente de valores, unidades y procedencia. Se identifican variables numéricas y claves de fecha. La dirección de cambio compara la primera y la última fila disponible en el orden aportado. Se conserva el índice de cada fila para que la afirmación sea verificable. |

`NarrativeLayout` 1.0.0 es una extensión de `CreativePlan`. Sus fuentes registran procedencia aportada o derivada. Los segmentos se identifican por fuente y offsets en puntos de código Unicode. `StoryBeat` contiene finalidad, segmentos, conceptos, entidades, datasets, restricciones y un tiempo estimado. Admite `Hook`, `Context`, `Explanation`, `Conflict`, `Comparison`, `TurningPoint`, `Resolution` y `Conclusion` cuando su intención está declarada. Puede haber varios beats en una escena y las escenas pueden compartir referencias de contexto. Cada `SceneRequirement` enlaza beats, segmentos, datos y anclas y expresa las necesidades audiovisuales de forma independiente del catálogo. `narrativeTrace` vincula la escena con el requisito y su encuadre.

Si Asistido asigna referencias de guion, debe cubrir todas una sola vez y en orden. Si omite esa asignación, el orquestador reparte fragmentos consecutivos entre las escenas disponibles en proporción a sus tiempos objetivo, respetando las pausas. Los planes deterministas pueden fijar la asignación mediante texto literal por escena. Un reparto incompatible se rechaza antes de programar trabajos audiovisuales. `spoken`, `silent` y `unassigned` distinguen narración, silencio y audio importado pendiente de atribución. Las estimaciones del plan no fijan timestamps ni recortan el audio. [Esquema de trazabilidad](../../../contracts/schemas/narrative-layout.schema.json) · [Creative Plan](../../../contracts/schemas/creative-plan.schema.json) · [Diagrama Mermaid](06-narrative-workflow.mmd)

El orquestador aplica la materialización desde la versión de workflow 1.2.0. Los planes y los trabajos de las versiones anteriores conservan sus contratos, historial y rutas de lectura. La detección de un trabajo creativo anterior mantiene su formato de salida. El esquema de plan sigue aceptando documentos sin `narrativeLayout`. Audio Manifest, Caption Track y SemanticAnchor conservan sus contratos. La aprobación y la ejecución continua usan la política vigente de la producción.

## Ejemplo antes y después

La evidencia usa un proveedor simulado, tres escenas y una tabla de dos lecturas. Incluye el Production Brief íntegro, la propuesta, una reconstrucción del resultado anterior a partir de `knownInputs`, el plan actual producido por el materializador real y el clip estadístico extraído de `compiled.json`. [Comparación JSON](evidence/06-narrative-comparison.json) · [Código de reproducción](evidence/compare-narrative.py)

| Escena o dato | Proyección anterior | Plan materializado |
|---|---|---|
| Apertura | Todo el guion en la primera escena. | «Observamos el medidor.» vinculado con el segmento de apertura y el propósito `Hook`. |
| Pausa | Escena sin texto y sin evidencia de que sea una pausa. | `silent` explícito, sin segmentos de voz, con requisito y encuadre propios. |
| Cierre | Escena sin narración. | «Comparamos los dos meses. El consumo fue menor.» distribuido en dos beats vinculados al requisito de comparación. |
| Consumo | Tabla aportada, sin evidencia narrativa estructurada. | La comparación `decrease` referencia las filas 0 y 1. El gráfico compilado conserva **35 y 29 kWh**, sus fechas y la fuente **Medidor de campo**. |

## Archivos y justificación

| Archivos | Cambio |
|---|---|
| `backend/contracts/schemas/{production-brief,creative-plan,scene-requirement,narrative-layout}.schema.json`, `contracts/{generated,fixtures}`, `contracts/openapi.json`, `shared_kernel/contracts.py` y `frontend/src/shared/api/generated.ts` | Fuentes diferenciadas, grafo narrativo, validadores derivados y casos de contrato compartidos. |
| `shared_kernel/narrative.py`, `production/domain/workflow.py` y `production/adapters/persistence.py` | Segmentación y reconstrucción, materialización y revisión transaccional, validación previa a audio y continuidad del historial. |
| `projects/application/config.py`, `registry/application/template_parameters.py` y Studio `workspaces.tsx`, `render-plan.ts`, `studio.tsx`, `store.ts` | Preferencias y payload diferenciados, preservación del guion al seleccionar voz, compatibilidad con plantillas y descarte de trazas obsoletas al editar localmente. |
| `workers/creative/src/{plan,structured,skills,worker}.ts`, `packages/messaging/src/index.ts` y `skills/narrative-planner/SKILL.md` | Contexto estructurado para el turno existente. La propuesta expresa intenciones, silencios y referencias. La reparación localizada conserva esos campos. |
| `modules/audio/application.py`, `workers/audio/main.py`, `packages/scene-compiler/src/{index,narrative}.ts` | Entrega por escena, evidencia literal de alineación y verificación del grafo y de los datos en el compilador. |
| `backend/tests/test_{narrative_pipeline,audio,production_audio_settings,production_integration}.py`, `workers/creative/test/creative.test.ts` y `frontend/tests/flows.spec.ts` | Regresiones deterministas, contratos entre lenguajes, audio simulado, orquestación con proveedor simulado y captura del payload real de Studio. |
| `06-narrative-workflow.mmd`, `evidence/{compare-narrative.py,06-narrative-comparison.json,verify-diagrams.mjs}` y este informe | Diagrama y evidencia reproducible del recorrido y los cambios. |

## Verificación y reproducción

| Comprobación | Evidencia |
|---|---|
| `pnpm check` | Pasaron lint, arquitectura, tipos, 120 pruebas Python, 75 pruebas TypeScript y el build de Studio y del paquete Python. Las pruebas incluyen reconstrucción Unicode, conservación de pausas, límites de la edición manual, audio simulado, compilación real y rechazo de trazas alteradas. |
| Contratos | 54 casos TypeScript. Pasaron la comprobación de derivados del JSON Schema y la de OpenAPI. |
| Proveedor simulado | 13 pruebas del Creative Worker. Cubren referencias complementarias, reparación localizada, compatibilidad del formato anterior y ausencia de reservas creativas en Manual y Plantilla. |
| PostgreSQL y RabbitMQ | 12 pruebas de integración aprobadas con servicios efímeros. Cubren recepción del resultado creativo simulado, validación y aprobación de la revisión vigente antes de pasar a la ruta audiovisual. |
| Navegador | 6 flujos aprobados, con 3 condicionales omitidos. El caso Asistido comprueba el payload con las fuentes por separado, el texto distribuido en la revisión guardada, la pausa y la autorización de compilación. |
| Compilación y diagrama | Scene Compiler generó el clip estadístico del ejemplo. El verificador produjo SVG para los seis diagramas y comprobó la presencia de los 21 estados. |

Desde la raíz del workspace, con Docker Desktop iniciado para la prueba aislada.

```powershell
pnpm check
pnpm --filter @apve/contracts run check
pnpm openapi:check
pwsh -NoProfile -File backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio
$audit = 'backend/docs/audits/production-workflow/evidence'
python -m uv run --project backend --locked python "$audit/compare-narrative.py" | Set-Content -Encoding utf8 "$audit/06-narrative-comparison.json"
node "$audit/verify-diagrams.mjs"
```

## Límites y verificaciones pendientes

- Los escenarios prueban la distribución literal, referencias, silencios y afirmaciones estadísticas estructuradas. La adecuación semántica de las composiciones y las afirmaciones libres sigue requiriendo revisión humana. Los resultados creativos proceden de simulaciones.
- La implementación describe el encuadre compatible con la cámara actual de cada escena. La selección de recursos por requisito y las secuencias de varios encuadres quedan fuera de esta fase.
- Cuando hay audio importado sin guion ni narración por escena, la atribución queda pendiente. Las pausas explícitas en esa ruta requieren texto asignado antes de procesar el plan.
- Quedan por verificar una alineación con Piper y WhisperX reales, su efecto en subtítulos de una entrega completa y el resultado visual final. Se ejercitaron el contrato de alineación, el pipeline con proveedores simulados y el compilador real sin render de video.
