# CP-03 · Dirección audiovisual y puesta en escena procedural

CP-03 incorpora T04–T07 al trabajo controlado `creative.compose` con el brief, la narrativa validada, el catálogo y la unidad de CP-01. El camino iniciado por los workers desplegados conserva su política de activación. `MASTER_SPEC.md`, *Advanced Procedural Cinematic Engine* y los resultados de CP-02 están ausentes de esta copia. El recorrido controlado consume `NarrativeLayout` y `WordAlignment` existentes. Una interfaz de solo lectura permite suministrar referencias de afirmaciones que otra etapa haya validado. Los ejemplos las aportan como fixtures y preservan los datos y fuentes del plan. [CP-00](../cp-00/README.md) · [CP-01](../cp-01/README.md) · [PLANS.md](../../../../PLANS.md)

```mermaid
flowchart LR
  locked["Narrativa validada y audio medido opcional"] --> t04["T04 · Dirección global y requisitos"]
  t04 --> t05["T05 · Creative Router y Registry"]
  t05 -->|"A · receta suficiente"| ready["Shots de plantilla parametrizada"]
  t05 -->|"B · recursos aprobados"| t06["T06 · Composición por lote"]
  t05 -->|"C · requisito no cubierto"| request["AssetRequest · REQUESTED"]
  request -->|"Equivalencia aprobada y presupuesto"| t04
  request -->|"Sin equivalente fiel"| stop["BLOCKED_CAPABILITY"]
  ready --> t07["T07 · Resolución temporal determinista"]
  t06 --> t07
  locked --> t07
  t07 -->|"Error de la unidad"| repair["Una reparación localizada"]
  repair --> t06
  t07 --> dsl["Video DSL · pistas y evaluación por fotograma"]
```

## Artefactos de la fase

| Resultado | Evidencia reproducible |
| --- | --- |
| T04 · Global Visual Direction | [Dirección global](evidence/global-visual-direction.json), [Scene Requirements](evidence/scene-requirements.json) y [narrativa congelada](evidence/narrative-input.json). Hay 4 escenas y 7 shots. Cuatro encuadres comparten la intención narrativa de la conversación en la oficina. |
| T05 · Resource Assignment Plan | [Asignaciones](evidence/resource-assignment-plan.json) para oficina y dos personajes, terminal, diagrama y gráfico. La escena de terminal usa `template.technology@2.0.0` materializada por Registry. La variante sin capacidad de mapas conserva una [AssetRequest](evidence/blocked-capability.json) en `REQUESTED` y devuelve `BLOCKED_CAPABILITY`. |
| T06 · Scene & Shot Plan | [Plan de shots](evidence/scene-shot-plan.json) con recursos por capa, continuidad de identidades, encuadres, iluminación, estados inicial/final y acciones ligadas a StoryBeats. [Plan declarativo completo](evidence/cinematic-plan.json) · [Lotes, skills y uso simulado](evidence/selection-and-budget.json) |
| T07 · Synchronized Audiovisual Plan | [Video DSL de la composición híbrida](evidence/synchronized-audiovisual-plan.dsl.json) y [Video DSL con narración medida](evidence/measured-audio.dsl.json). La variante medida reutiliza [el WAV existente](../../../examples/results/narrated-word-anchor.wav), [su alineación y subtítulos](../../../examples/results/narrated-word-anchor.narration.json) y deja una [referencia de sincronización](evidence/measured-audio-reference.json). |
| Render local | [Fragmento de cuatro shots](evidence/render-cuatro-shots.mp4) · [Oficina y personajes](evidence/render-frame-7.png) · [Diagrama](evidence/render-frame-146.png) · [Gráfico](evidence/render-frame-201.png) · [Ancla y subtítulos con audio preservado](evidence/render-word-anchor.mp4) |

## Decisiones por etapa

- **T04.** Primero se valida el contrato de dirección y luego se comprueban los identificadores, el orden de escena, las relaciones adyacentes, los requisitos asociados a StoryBeats, las acciones exigidas, las referencias a afirmaciones y las restricciones de formato, tema y costo. Cada shot expresa un acontecimiento y sus requisitos de capacidad. Una tarjeta, un dashboard o una capa de texto necesita justificación narrativa. La colocación, el componente y la animación se deciden más adelante. [Validación Global-to-Local](../../../workers/creative/src/cinematic-direction.ts)
- **T05.** Registry filtra por licencia, estado, acciones, capacidad exacta, versión habilitada, tema, costo y dependencias. El puerto reutiliza `route_scene` para ordenar los candidatos admisibles. Una receta adapta una escena materializada de una plantilla aprobada y evita el turno de T06 si conserva los slots, acciones y referencias requeridos. La estrategia B asigna versiones y hashes y deja al proveedor simulado la parametrización de las decisiones pendientes. La C propone una `AssetRequest` existente como dato, sin publicar ni extender el catálogo. Una redirección a T04 requiere equivalencia suministrada por el operador, solo cambia slots sin cobertura y consume la reserva de reparación. [Creative Router](../../../src/apve/modules/registry/domain/catalog.py) · [Asignación por shot](../../../workers/creative/src/cinematic-routing.ts) · [Puente al Registry local](../../../workers/creative/test/cinematic_registry_bridge.py)
- **T06.** Reusa el Context Builder y sus presupuestos. La dirección global se referencia por ID. Cada envelope local contiene los beats, entidades, restricciones, recursos y datos pertinentes a sus shots. La selección ocurre por escena y el agrupamiento por continuidad, capacidades y presupuesto. El proveedor solo propone propiedades, cámaras, estados y acciones dentro de contratos aprobados. La identidad conserva ID, recurso fijado y nombre entre planos. Una reparación vuelve a validar el lote afectado y conserva los demás. [Composición controlada](../../../workers/creative/src/cinematic-composition.ts) · [Contrato cinematográfico](../../../contracts/schemas/cinematic-plan.schema.json)
- **T07.** Los pesos relativos de los shots se distribuyen sobre el intervalo de su escena. El compilador resuelve palabras medidas, segmentos, beats y acciones o posiciones relativas con `BEFORE`, `AFTER`, `ON_START` y `ON_END`. Los cortes, eventos y fotogramas clave se calculan en software a los FPS del formato. Se rechazan referencias desconocidas, ciclos, eventos fuera del shot, acciones fuera de la capacidad registrada, cortes vacíos y posiciones declaradas fuera de las zonas seguras. Las pistas de audio y subtítulos conservan el anclaje del compilador existente y se comprueba la cobertura hasta la última palabra medida. El renderer evalúa easing nominal y eventos ya compilados. [Temporización](../../../packages/scene-compiler/src/cinematic-timing.ts) · [Scene Compiler](../../../packages/scene-compiler/src/index.ts) · [Composición Remotion](../../../packages/video-compositions/src/index.tsx)

### Matriz de casos, tareas, skills y capacidades

El Asistido ordinario 1.3.0 ya aplica el [reloj medido y la barrera factual de CP-02](../cp-02/README.md#orden-operativo) antes de su composición visual. La evidencia de los lotes cinematográficos T04–T07 descrita aquí continúa siendo controlada.

Esta matriz documenta los nombres de los casos originales. La [taxonomía activa de CP-01](../cp-01/README.md#tipologías-de-nicho) usa cuatro nichos. En T04 se aplican el alcance declarado del brief y el nicho de cada unidad. Dirección y composición pueden combinar varios nichos, con las mismas skills y el catálogo aprobado.

| Tipología | Tarea y representación | Skills de CP-01 pertinentes | Capacidad o recurso observado |
| --- | --- | --- | --- |
| Historia tecnológica | T04/T06. Hitos de prototipo, validación y adopción | `creative-director`, `scene-planner` | `timeline`, `interface.timeline` en la variante de prueba. |
| Emprendimiento | T04/T06/T07. Presentación de un prototipo y reacción de otro personaje | `creative-director`, `procedural-3d`, `character-animation`, `motion-design` | `world`, `office`, `character`, `vector`, acción `Point`. |
| Programación | T05. Comprobación ilustrada en terminal mediante una receta | `asset-discovery` como conocimiento de selección y Schema de recursos. La receta suficiente evita seleccionar un turno local. | `template.technology@2.0.0`, `interface.terminal`, `typography.animated-title`. |
| Inteligencia artificial | T06/T07. Flujo conceptual y movimiento de entrada | `scene-planner`, `video-dsl`, `motion-design` | `flow-diagram`, `interface.flow-diagram`. |
| Finanzas y datos | T04/T06/T07. Comparación de equipos en dos periodos sintéticos | `creative-director`, `data-storytelling`, `video-dsl` | `chart`, `bar-chart`, binding aprobado con fuente y unidades. |
| Híbrida | T04–T07. Pasa de contexto espacial y personajes a demostración y datos | Selección independiente de las skills anteriores por escena y necesidad. | Una unidad de cuatro shots de oficina y rutas de terminal, diagramas y gráficos en la misma producción. |

## Límites registrados

- El workspace carece del contrato ejecutable de Scene Recipes auditado en CP-00. La estrategia A se construyó como proyección de una plantilla aprobada existente, sin introducir un registro nuevo. T05 consulta el Router real mediante el puerto de la prueba controlada. La publicación de recursos conserva el flujo de revisión existente.
- El catálogo admite acciones nominales, cámaras y composición de capas. El ejemplo verifica dos personajes, un gesto con interlocutor y un corte de cámara. No acredita coreografía física, articulaciones libres, colisiones entre objetos ni mapas navegables. Los puntos de los estados de las capas se validan en la zona segura. El encuadre artístico y los límites completos de cada asset se revisan en los renders.
- El selector de proveedores conserva Codex SDK preferente y permite otra implementación compatible por selección explícita. Las pruebas usan dobles y el recorrido controlado carece de acceso autorizado a proveedores reales. Siguen pendientes el handoff durable con CP-02, la revisión de acceso real y el ensamblaje/publicación de CP-04.

[Verificaciones, métricas y reproducción](verification.md)
