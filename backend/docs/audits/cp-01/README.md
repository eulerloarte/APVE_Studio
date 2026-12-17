# CP-01 · Fundamentos del pipeline creativo y del contexto

La auditoría de CP-00 verificó el recorrido `creative.narrative` → narrativa persistida → `creative.compose`. CP-01 amplía ese recorrido dentro de Production. El mapa de contextos, `AGENTS.md` y `PLANS.md` siguen siendo las referencias locales. `MASTER_SPEC.md` y *Advanced Procedural Cinematic Engine* siguen ausentes del workspace, por lo que queda pendiente ese contraste documental. [Auditoría CP-00](../cp-00/README.md) · [Plan de evolución](../../../../PLANS.md)

## Ejecución y contratos

```mermaid
flowchart LR
  t00["T00 · Normalizar brief"] --> t01["T01 · Narrativa"]
  t01 --> t02["T02 · Duraciones"] --> t03["T03 · Audio o ninguna pista"]
  t01 --> t04["T04 · Dirección"] --> t05["T05 · Registry"]
  t01 --> t06["T06 · Composición por lotes"]
  t03 --> t06
  t04 --> t06
  t05 --> t06
  t03 --> t07["T07 · Referencias de movimiento"]
  t06 --> t07
  t01 --> t08["T08 · Ensamblaje"]
  t06 --> t08
  t07 --> t08
  t08 --> plan["Creative Plan · PLAN_VALIDATED"]
```

| Etapa | Dependencias | Ejecutor y unidad | Contrato, validador y artefacto de CP-01 | Presupuesto |
| --- | --- | --- | --- | --- |
| T00 · Production Brief Normalization | ∅ | Production, producción | `ProductionBrief` validado en API → referencias de idioma, modalidad y duración en `CreativeStageArtifact`. | Local. |
| T01 · Narrative Intelligence | T00 | `creative.narrative`, producción. Guion definitivo puede resolverse en Production. | `CreativeNarrative` → `CreativePlan` narrativo y `NarrativeLayout` mediante el handoff existente. | Simulado por producción, respuesta estructurada. |
| T02 · Narration Preparation & Duration Planning | T01 | Production, producción | Mapa con las duraciones positivas del plan ya materializado. | Local. |
| T03 · Audio Synthesis, Alignment & Captions | T02 | Production en CP-01, futura etapa Audio, producción | `audioMode=none` como checkpoint explícito. El contrato de expansión admite `AudioManifest`. | Local, sin síntesis ni alineación nuevas. |
| T04 · Audiovisual Direction | T01 | Production en CP-01, producción | Proyección de objetivo, estilo y restricciones como `CreativeDirectionReference`. | Local en CP-01. El constructor admite envelope global. |
| T05 · Contextual Asset Routing | T04 | Registry a través de Production, producción | Los `SceneRequirement` alimentan `creative_candidates`. Se fija la lista ordenada de manifiestos aprobados y se vincula su revisión al trabajo. | Local, límite existente de candidatos. |
| T06 · Scene & Shot Planning | T01, T03, T04, T05 | `creative.compose`, una unidad durable con lotes simulados identificados | Esquema visual existente sobre el plan narrativo. Valida identidad y orden, recursos aprobados, propiedades y bindings. | Máximo inicial de cuatro shots por lote y envelope local de 8.000 tokens estimados, incluida reserva de 1.600. |
| T07 · Motion & Semantic Synchronization | T03, T06 | Production, referencias por escena | Conserva las referencias declarativas a anclas del plan validado. Los tiempos medidos siguen siendo responsabilidad del pipeline de audio y del compilador. | Local. |
| T08 · Creative Plan Assembly | T01, T06, T07 | Production, producción | Materializa `CreativePlan` versionado mediante `attach_composition` y la persistencia existente. | Local. |

Las flechas expresan barreras de artefactos **validados**. Cada unidad usa `PENDING`, `RUNNING`, `VALIDATED`, `FAILED` o `CANCELLED`. `CreativeGraph` rechaza ciclos y referencias desconocidas al construir el DAG. La ejecución serial sigue a cargo de Production. El plan final pasa por la política de revisión que usa el orquestador vigente. [Grafo](../../../src/apve/modules/production/domain/creative_pipeline.py) · [Artefactos](../../../contracts/schemas/creative-stage-artifact.schema.json) · [Checkpoints](../../../src/apve/modules/production/adapters/creative_checkpoints.py)

## Identidad, mensajería y recuperación

`CreativeWorkUnit.id` identifica de forma estable producción, versión objetivo del plan, etapa y clave lógica de trabajo. `revision` versiona la unidad y `attempt` registra el intento con las mismas dependencias. Un identificador de artefacto estable se versiona por separado. `contentHash` representa los bytes JSON canónicos, y `dependencyHash` reúne identidades, contratos, versiones de contrato, contenido y políticas efectivas. Se registran las revisiones de referencia incluso cuando revalidar el mismo contenido permite reutilizar la salida anterior. Cambiar la dirección reevalúa sus descendientes. Cambiar el resultado de composición preserva los checkpoints narrativos cuando sus dependencias siguen vigentes.

La migración `0009_creative_work_units` agrega una tabla y su índice, sin remover estructuras previas. El downgrade se bloquea cuando existen revisiones de trabajo. T01 sigue siendo recuperable a través de `creative_narratives`. T08 sigue en `plan_versions`. Las referencias deterministas de etapas intermedias y los candidatos de T05 se guardan con la unidad y se sirven al worker desde la revisión referenciada por T06. Los resultados narrativos y de composición conservan sus artefactos de trabajo actuales. [Migración](../../../migrations/versions/0009_creative_work_units.py) · [Contrato de unidad](../../../contracts/schemas/creative-work-unit.schema.json)

Los comandos conservan tipos, Outbox y RabbitMQ. El lease actual marca el comienzo de la unidad, y los resultados se codifican en `JobResult` con un recibo opcional para trabajos controlados. Production coteja trabajo, versión de producción y ejecución, fencing token y los tres campos del recibo que identifican unidad, revisión y dependencias. Los duplicados conservan una sola aceptación. Los recibos obsoletos se descartan antes de Inbox. El mismo commit persiste salida, checkpoint y avance. Una revisión válida puede reutilizarse al reintentar composición. Cada recibo simulado guarda modelo, skills aprobadas seleccionadas, lotes y motivos de agrupación, consumo sintético, estimaciones y duración local de la unidad. [Resultados](../../../contracts/schemas/job-result.schema.json) · [Orquestación](../../../src/apve/modules/production/adapters/persistence.py)

La ejecución controlada se activa únicamente al construir la API de prueba con `ApiConfig.controlled_creative_pipeline=True`, para Asistido secuencial, con revisión obligatoria y sin audio. El worker real rechaza el marcador de simulación y las reservas reales quedan bloqueadas también en la API. La prueba aislada toma el input del trabajo real, ejecuta el Context Builder y el proveedor simulado de TypeScript y publica el artefacto y el recibo por el mismo RabbitMQ. No se agrega un consumidor desplegable, servicio, ruta HTTP pública ni variable de entorno para activar producción. Manual, Plantilla y `creative.plan` conservan sus caminos. [Configuración](../../../src/apve/bootstrap/config.py) · [Worker existente](../../../workers/creative/src/worker.ts) · [Doble controlado](../../../workers/creative/test/controlled-context.ts) · [Integración](../../../tests/test_production_integration.py)

## Skills, contexto y proveedores

El índice existente declara tareas, tipologías, capacidades, condiciones, dependencias, referencias, instrucciones obligatorias (`SKILL.md`) y tamaño estimado. Se mantienen las 14 identidades, versiones, cuerpos y activaciones históricas. El resolver selecciona una principal cuando la tarea lo admite y complementa por tipología, capacidad y decisión pendiente de cada escena. Las dependencias se resuelven una vez por envelope y se justifican con su skill de origen. El manifiesto explica también las exclusiones. `token-optimization` conserva compatibilidad histórica mientras sus límites pasan al contrato y presupuesto contextual. `asset-discovery` se acota al enrutamiento o a una decisión explícita de faltantes, y las reglas de alcance de `video-dsl` quedan vinculadas al Creative Plan y a la compilación. Desarrollo y revisión artística quedan fuera de los turnos fundacionales. [Índice](../../../skills/index.json) · [Resolver](../../../workers/creative/src/context-skills.ts)

El envelope comienza con instrucciones protegidas y etiqueta la etapa y su contrato. A continuación contiene dirección y restricciones, las skills versionadas aprobadas, datos delimitados de la unidad, recursos compatibles y contrato de salida con sus validadores. El esquema estricto se entrega fuera del texto y se incluye en la estimación. Los permisos y el presupuesto se fijan a partir de la unidad emitida por Production. El texto de un guion conserva su contenido como dato y carece de autoridad sobre proveedor, archivos, herramientas, concurrencia o presupuesto. [Context Builder](../../../workers/creative/src/context-envelope.ts)

Narrativa y dirección global tienen alcance de producción. Los lotes locales reúnen shots contiguos con capacidades compatibles y la misma continuidad declarada. Exceso de shots, de contexto o cambio de continuidad/capacidades provoca un corte documentado. Si un solo shot o un envelope global excede el presupuesto, se bloquea la ejecución antes de llamar al proveedor. La estimación usa bytes de prompt y esquema divididos entre tres y reserva espacio para sobrecarga, razonamiento y salida. La ruta controlada ejecuta llamadas en serie y permite como máximo una reparación por unidad y revisión. Los lotes se registran dentro del mismo trabajo de composición, con identificadores y motivos. La planificación y persistencia de trabajos de escena independientes queda para CP-03 y CP-04. [Límites y recibos](../../../workers/creative/test/controlled-context.ts)

Los puertos existentes aceptan ChatGPT preferente para narrativa y Codex como selección alternativa explícita. Para audiovisual Codex es preferente y ChatGPT puede registrarse explícitamente si implementa `AudiovisualProvider`. CP-01 solo permite verificar esa compatibilidad con un doble, porque el adaptador ChatGPT actual implementa narrativa. `DeterministicExecutor` representa servicios locales. La selección falla si falta el proveedor elegido. [Puertos](../../../workers/creative/src/provider.ts) · [Selección de proveedor](../../../workers/creative/src/context-providers.ts)

La copia instalada de Codex SDK `0.172.0` declara `ThreadOptions.workingDirectory`, `sandboxMode`, `networkAccessEnabled`, `webSearchMode` y `approvalPolicy`, más `TurnOptions.outputSchema` y cancelación por `AbortSignal`. `runStreamed` emite `turn.completed.usage` con tokens de entrada, caché, escritura en caché, salida y razonamiento. El adaptador real existente registra entrada, caché leída y salida. El envelope presenta un prefijo estable y el SDK no expone una clave de caché de prompt en `TurnOptions`. Cualquier ventaja de caché queda como hipótesis para CP-05. Se conservaron sin cambios los permisos y el aislamiento del adaptador real. [Adaptador instalado en el workspace](../../../workers/creative/node_modules/@openai/codex-sdk/dist/index.d.ts#L119) · [Implementación de APVE](../../../workers/creative/src/provider.ts#L234)

## Límites y aceptación

- La normalización, identidad, DAG, barreras, checkpoints, selección, contextualización y políticas iniciales están disponibles con simulaciones. Los pasos T01–T08 usan handoffs vigentes o referencias verificadas. La lógica narrativa nueva, el audio previo a la planificación, la planificación cinematográfica, la ejecución concurrente, Knowledge Registry y frontend avanzado quedan para sus fases.
- La activación real, la autorización de una cuenta ChatGPT, la revisión del mecanismo OAuth local pendiente desde CP-00 y cualquier cambio a aislamiento o publicación requieren revisión explícita. La aceptación de proveedores y modelos reales, la reutilización de caché y calidad quedan pendientes de evidencia autorizada.
- El ZIP original de CP-00 continúa siendo la referencia de compatibilidad. El workspace carece de revisión Git verificable. Se conservaron los entry points de producción y las revisiones históricas.

Los comandos, conteos y pendientes se registran en [Verificaciones](verification.md). CP-02 requiere inicio explícito.

## Tipologías de nicho

En Studio, **Asistido → Tipologías de nicho** permite marcar varias opciones. **Automático** deja el campo ausente y T01 puede inferir el nicho por unidad si interviene un proveedor. Las selecciones llegan a `POST /api/v1/productions` en `brief.narrativeProfile.typologies` y Production las conserva con el resto del perfil. En T04 se usan como guía global y por escena. Los proveedores de la ruta Asistido vigente también reciben la selección y las directrices visuales.

| Nicho activo | Lenguaje visual | Equivalencias históricas de lectura |
| --- | --- | --- |
| `tecnico-consola` | Consola, código, pasos técnicos y resultados de la demostración. | `programacion`, `inteligencia-artificial` |
| `historia-tecnologica` | Cronologías, hitos, continuidad de época y reconstrucciones respaldadas. | `historia-tecnologica` |
| `comparativa-negocios` | Criterios consistentes, encuadres comparables y contraste de alternativas. | `emprendimiento` |
| `analisis-y-guia` | Gráficos con fuente y unidades, guías por pasos y roadmaps. | `finanzas`, `visualizacion-de-datos`, `divulgacion` |

`hibrido` queda como etiqueta histórica sin equivalencia por sí sola. Las combinaciones nuevas se representan con varios nichos explícitos. Se conservan los briefs, checkpoints, planes y patrones ya guardados con sus huellas originales. Las equivalencias se aplican al comparar tipos y preparar contexto. Los patrones históricos con solo `hibrido` conservan su registro histórico y quedan fuera del emparejamiento por nicho. Los cuatro nichos comparten el índice y los mismos directorios de skills. [Contratos y compatibilidad](../../../contracts/README.md) · [Selección de conocimiento](../cp-06/README.md)
