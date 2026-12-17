# CP-00 · Auditoría de arquitectura AS-IS

**Fecha de corte:** 13 de diciembre de 2026, Lima. El alcance reúne inspección de código, referencia local y verificaciones de diagnóstico. La ruta a evolucionar es **`creative.narrative` → revisión persistida → `creative.compose`**, implementada en el Production Orchestrator actual. El punto de comparación es **`creative.plan`**. Los cuatro procesos consumidores observados incluyen **un** Creative Worker, con tres tipos de trabajo habilitados.

[Inventario de skills](skills.md) · [Manifiesto de referencia](baseline.md) · [Verificaciones](verification.md) · [Harness](../../../workers/creative/benchmark/README.md) · [Plan CP-00 a CP-07](../../../../PLANS.md)

## Autoridad y evidencia disponible

Se inspeccionó [AGENTS.md](../../../../AGENTS.md), el único archivo aplicable en la raíz y los árboles de código de la fase. Su requisito de revisión explícita cubre cualquier cambio a guardarraíles, aislamiento o publicación en fases posteriores. CP-00 se limita a documentación, evidencia y un harness fuera de los entry points de producción. Las reglas permanentes se registran en `PLANS.md`.

`MASTER_SPEC.md` y la extensión *Advanced Procedural Cinematic Engine* carecen de una copia identificable en este workspace. Los informes 05–07 ya registran esa ausencia. El contraste normativo queda bloqueado por esos dos documentos. Se inspeccionó el motor ejecutable (`scene-compiler`, `video-compositions`, renderer, registro y paquetes audiovisuales) y se trazó contra el [Context Map](../../architecture/context-map.md), [ADR 001–004](../../adr/README.md), [mapa de funcionalidades](../../feature-map/generator.md) y las [fases anteriores](../../architecture/progress.md). La regla de revisión de `AGENTS.md` continúa aplicando a cambios posteriores en esas áreas.

## Arquitectura efectiva

```mermaid
flowchart LR
  studio["Studio · Next.js / React"] --> api["FastAPI · Projects / Production / Registry"]
  api --> orchestrator["ProductionStore · orquestación"]
  orchestrator --> pg[("PostgreSQL · revisiones, eventos, Outbox e Inbox")]
  api --> registry["Registry · router, versiones y snapshots"]
  registry --> pg
  orchestrator -->|"Outbox: comandos"| rabbit["RabbitMQ"]
  rabbit --> creative["Creative Worker · TypeScript"]
  rabbit --> audio["Audio Worker · Python"]
  rabbit --> render["Render Worker · TypeScript"]
  rabbit --> quality["Quality Worker · Python"]
  creative --> codex["Codex SDK · narrativa y audiovisual"]
  creative --> chatgpt["ChatGPT autorizado · narrativa"]
  audio --> localAudio["Piper / WhisperX / FFmpeg"]
  render --> engine["Scene Compiler / Remotion / Three.js"]
  quality --> probe["FFprobe / FFmpeg · QualityReport"]
  creative -->|"JobResult"| rabbit
  audio -->|"JobResult"| rabbit
  render -->|"JobResult"| rabbit
  quality -->|"JobResult"| rabbit
  rabbit -->|"Inbox: resultados"| orchestrator
  api --> media[("Almacenamiento local · artefactos SHA-256")]
  creative --> media
  audio --> media
  render --> media
  quality --> media
```

Production controla la transición global dentro del monolito modular. `ProductionStore` concentra transacciones, coordinación y adaptación de persistencia, con reglas de transición en el dominio, DTO en aplicación y ensamblado en `creative_handoff.py`. El límite público es `public.py`. El API compone los módulos y construye los insumos del trabajo. Studio usa API tipada y también puede compilar previsualizaciones locales con los mismos contratos. [Servicio API](../../../src/apve/bootstrap/api.py#L189) · [Módulo Production](../../../src/apve/modules/production/public.py) · [Máquina de estados](../../../src/apve/modules/production/domain/workflow.py#L5) · [Editor](../../../../frontend/src/features/studio/editor.tsx)

## Del Production Brief a Video DSL

```mermaid
flowchart TD
  brief["Brief validado · proyecto y revisión"] --> action{"Acción y plan vigente"}
  action -->|"Guardar o reutilizar"| plan["Creative Plan versionado · PLAN_VALIDATED"]
  action -->|"Generar Plantilla"| template["Materializar plantilla fijada"] --> plan
  action -->|"Generar Manual"| conflict["409 · requiere un plan explícito"]
  action -->|"Generar Asistido"| config{"Configuración creativa efectiva"}
  config -->|"Ausente"| mono["creative.plan · turnos de plan y reparación opcional"]
  mono --> materialize["Validación y materialización narrativa 1.2.0"] --> plan
  config -->|"Presente"| existing{"Narrativa guardada en reintento o guion definitivo"}
  existing -->|"No disponible"| narrative["creative.narrative · Codex o ChatGPT"]
  narrative --> validate["Validar, materializar y persistir narrativa"]
  existing -->|"Disponible"| validate
  validate --> compose["creative.compose · Codex + candidatos del registro"]
  compose --> attach["Adjuntar la propuesta visual a la narrativa fijada"] --> plan
  plan --> policy{"Política y disponibilidad"}
  policy -->|"REVIEW_REQUIRED"| review["Edición y aprobación de la revisión"]
  policy -->|"CONTINUOUS"| audio{"Modo de audio"}
  review --> audio
  audio -->|"Generado o importado"| voice["Síntesis local o WAV importado → alineación y subtítulos"]
  audio -->|"Sin narración"| compile["Congelar Registry Snapshot y compilar Video DSL"]
  voice --> compile
  compile --> preview["Vista previa Remotion"] --> gate["Quality Gate de vista previa"]
  gate --> final["Render final Remotion"] --> finalGate["Quality Gate final"] --> completed["COMPLETED · publicación"]
```

1. Studio crea producciones Manual, Plantilla o Asistida y envía acciones explícitas `generate`, `render` y `approve`, con versiones esperadas. `AUTOMATIC` permanece en `ProductionBrief`, el presupuesto y el worker, pero queda fuera del DTO de altas y la interfaz actuales. La API persiste el brief normalizado, la configuración efectiva y el origen del plan. Manual y Plantilla pueden avanzar mientras el proveedor creativo está indisponible. [Formulario de Studio](../../../../frontend/src/features/studio/workspaces.tsx#L72) · [Acciones de Studio](../../../../frontend/src/features/studio/studio.tsx#L229) · [DTO](../../../src/apve/modules/production/application/dto.py#L17) · [Alta](../../../src/apve/modules/production/adapters/persistence.py#L133) · [Arranque](../../../src/apve/modules/production/adapters/persistence.py#L736)
2. **Monolítica.** Si falta `creativeSettings`, la transición a `PLANNING` usa `STAGE_JOBS` y encola `creative.plan`. El API agrega candidatos aprobados del registro. El worker crea un workspace temporal y escribe `AGENTS.md`, `catalog.json`, `output.schema.json` y las skills seleccionadas. `planProduction` concatena reglas estáticas con una línea JSON que lleva el brief, segmentos si están disponibles y un catálogo que conserva identificador, versión, descripción, capacidades, acciones y esquema de propiedades. Estima `(bytes de prompt + esquema + skills) / 3`, recorta la cola del catálogo y reserva antes del turno. El codec transforma esquemas a un subconjunto estricto y valida la propuesta. `knownInputs` conserva datos, controla IDs y normaliza duración. Los trabajos antiguos sin segmentos activan `legacyWorkflow`, que asigna el guion literal completo a la primera escena. El workflow 1.2.0 materializa narrativa al persistir el plan. [Selección del job](../../../src/apve/modules/production/adapters/persistence.py#L860) · [Workspace y flags](../../../workers/creative/src/worker.ts#L20) · [Prompt y reparación](../../../workers/creative/src/plan.ts#L108) · [Codec](../../../workers/creative/src/structured.ts#L106) · [Persistencia del plan](../../../src/apve/modules/production/adapters/persistence.py#L463)
3. **Secuencial.** El bootstrap proporciona `creative_defaults` al crear Asistido. Si solo hay guion definitivo, `definitive_script` materializa escenas y omite la inferencia narrativa. Las demás entradas usan `creative.narrative`. `creative_narrative_inputs` calcula segmentos de guion, descripción, prompt y objetivo. `planNarrative` envía instrucciones narrativas, esos segmentos y datos autorizados sin catálogo audiovisual. El orquestador verifica `CreativeNarrative`, conserva el guion literal, escala duraciones y materializa `NarrativeLayout`. Guarda la revisión en `production.creative_narratives` usando producción, versión objetivo de plan y hash del brief. `production.narrative_validated` indica el resultado y el estado de disponibilidad para composición. [Configuración y alta](../../../src/apve/modules/production/adapters/persistence.py#L166) · [Segmentación](../../../src/apve/shared_kernel/narrative.py#L60) · [Prompt narrativo](../../../workers/creative/src/narrative.ts#L23) · [Handoff](../../../src/apve/modules/production/application/creative_handoff.py#L31) · [Checkpoint transaccional](../../../src/apve/modules/production/adapters/persistence.py#L1045) · [Recepción de narrativa](../../../src/apve/modules/production/adapters/persistence.py#L1425)
4. **Composición.** `job_input` exige la revisión narrativa. `creative_candidates` usa capacidades, acciones y restricciones de `SceneRequirement` mediante `route_scene`. Luego ordena candidatos por coincidencias de texto y aplica un límite global. El planificador audiovisual compacta el contexto, elimina candidatos de datos si el brief carece de datasets y prioriza un representante por familia antes de recortar por contexto. El esquema visual permite `id`, `layers`, `environment`, `camera`, `transition` y `anchors`. Se conserva orden e identidad de las escenas y `attach_composition` verifica bindings, conserva narración e intención y actualiza trazas de planos y anclas. [Enriquecimiento del input](../../../src/apve/bootstrap/api.py#L751) · [Consulta contextual](../../../src/apve/modules/registry/adapters/persistence.py#L229) · [Router](../../../src/apve/modules/registry/domain/catalog.py#L156) · [Contexto audiovisual](../../../workers/creative/src/plan.ts#L79) · [Esquema audiovisual](../../../workers/creative/src/structured.ts#L129) · [Ensamblado](../../../src/apve/modules/production/application/creative_handoff.py#L118)
5. **Aprobación y compilación.** `REVIEW_REQUIRED` termina planificación en `PLAN_VALIDATED` y exige una aprobación revisionada. `CONTINUOUS` vuelve a comprobar disponibilidad audiovisual y preserva el plan si la ruta se bloquea. Tras el audio opcional, Registry congela versiones y dependencias de los componentes. El compilador valida trazas, hashes, propiedades, datos, tiempo de escena y referencias de alineación. Emite Video DSL con pistas, frames y Render Manifest. El renderer produce preview y final y ambos pasan por Quality antes de publicar. [Aprobación](../../../src/apve/modules/production/adapters/persistence.py#L794) · [Salida creativa](../../../src/apve/modules/production/adapters/persistence.py#L1456) · [Snapshot](../../../src/apve/modules/registry/adapters/persistence.py#L271) · [Compilador](../../../packages/scene-compiler/src/index.ts#L170) · [Validación y publicación](../../../src/apve/modules/production/adapters/persistence.py#L1513)

## Procesos y contratos

| Proceso | Trabajos consumidos | Entrada, responsabilidad y salida |
| --- | --- | --- |
| Creative Worker (TS) | `creative.plan`, `creative.narrative`, `creative.compose` | Usa `ProductionBrief`, `NarrativeSegment`, catálogo o plan narrativo según el job. Valida el resultado estructurado y produce `narrative.json` (`CreativeNarrative`) o `plan.json` (`CreativePlan`), más `usage.json` (`UsageReport`). El presupuesto y la deduplicación pertenecen a Intelligence/Production. [Consumidor](../../../workers/creative/src/worker.ts#L74) · [Presupuesto](../../../workers/creative/src/budget.ts#L8) |
| Audio Worker (Python) | `audio.generate`, `audio.align` | Sintoniza guion por escena y voz local con Piper, o usa WAV importado. WhisperX/CTC alinea, WhisperX ASR transcribe cuando corresponde y FFmpeg prepara medios. Publica WAV y, según el trabajo, `AudioManifest`, `WordAlignment` y `CaptionTrack`. `audio.transcribe`, `audio.captions` y `audio.mix` existen como tipos de job. Las capacidades del pipeline se realizan dentro de los dos trabajos consumidos. [Worker](../../../workers/audio/main.py#L36) · [Adaptadores](../../../src/apve/modules/audio/adapters.py) |
| Render Worker (TS) | `render.compile`, `render.preview`, `render.final` | Compila el plan, un snapshot y audio opcional en `CompiledVideoDSL`. Usa Remotion/Chromium/FFmpeg para MP4 de preview y final. `render.scene` figura en los tipos y Studio tiene preview local. El consumidor normal declara los tres trabajos anteriores. [Worker](../../../workers/rendering/src/worker.ts#L11) · [Render](../../../workers/rendering/src/worker.ts#L28) |
| Quality Worker (Python) | `quality.validate` | Inspecciona un MP4 referenciado y su DSL. FFprobe/FFmpeg validan decodificación, dimensiones, FPS, duración, frames, cuadros negros muestreados y ventanas de voz. Production decide el avance a partir del `QualityReport` ligado al artefacto. [Worker](../../../workers/quality/run.py#L21) · [Validación](../../../src/apve/modules/quality/adapters/ffprobe.py#L182) |

`creative.repair` y `creative.review` figuran en `JobKind`. La reparación es una llamada acotada dentro de la misma ejecución audiovisual, con una reserva propia. La revisión por imágenes existe en `CodexSdkAdapter`, con 1–4 imágenes locales y un esquema `QualityReport`. La ruta ordinaria ejecuta Quality técnico. [Tipos declarados](../../../src/apve/modules/production/domain/workflow.py#L30) · [Reparación de escena](../../../workers/creative/src/plan.ts#L172) · [Método de revisión](../../../workers/creative/src/provider.ts#L316)

## Proveedores, estados y recuperación

- **Codex.** Usa CLI y SDK 0.172.0, sesión ChatGPT dedicada y workspace temporal. Comprueba versión, tipo de cuenta y disponibilidad sin ejecutar un turno creativo. El turno solicita un `outputSchema`, evalúa eventos de uso y aplica permisos `apve-read`, sin búsqueda web ni herramientas externas. Aborta ante eventos de comandos, escrituras, MCP o búsqueda web. Un turno inválido queda en `NEEDS_REPAIR`. [Checks y aislamiento](../../../workers/creative/src/provider.ts#L97) · [Turno y diagnóstico](../../../workers/creative/src/provider.ts#L234)
- **ChatGPT.** La ruta actual implementa autorización separada y el puerto narrativo. La API valida el lease y la selección de modelo antes de conceder acceso al worker. El adaptador usa salida estructurada, streaming y confirmación de finalización. El código HTTP usa una cookie local efímera para correlacionar el retorno OAuth con el navegador. El uso de ese flujo con una cuenta real queda pendiente de revisión frente al guardarraíl de cookies y de autorización explícita. Esa decisión afecta esa prueba de acceso. La falta de acceso bloquea el trabajo en el proveedor elegido, sin proveedor alternativo facturado. [Autorización HTTP](../../../src/apve/bootstrap/chatgpt_http.py) · [Concesión al worker](../../../src/apve/bootstrap/api.py#L783) · [Adaptador de narrativa](../../../workers/creative/src/chatgpt.ts#L87) · [Selección de puerto](../../../workers/creative/src/narrative.ts#L7)
- **Entrega y checkpoints.** Cada transición almacena un evento y puede crear Job y Outbox en la misma transacción. Al recibir un comando tipado de RabbitMQ, el worker adquiere un lease con fencing token, mantiene heartbeat y escribe artefactos por job/token. Inbox acepta la combinación de job y fence una sola vez, verifica intento, versión de ejecución y versión de plan, y valida referencias, SHA-256 y tamaño. Los eventos de estado, validación de narrativa, aprobación y readiness sirven a Studio mediante SSE. [Encolado](../../../src/apve/modules/production/adapters/persistence.py#L305) · [Relay](../../../src/apve/modules/production/adapters/persistence.py#L1202) · [Inbox](../../../src/apve/modules/production/adapters/persistence.py#L1338) · [Eventos de Studio](../../../../frontend/src/shared/hooks/use-production-sync.ts)
- **Reintentos y bloqueos.** Los jobs técnicos permiten hasta tres intentos con backoff y jitter. Expiración o fallo incierto de un job creativo conduce a `NEEDS_REPAIR` y exige reintento explícito. La narrativa validada se reutiliza si coincide la versión objetivo y el hash. Falta de sesión o cuota puede producir `WAITING_FOR_AUTH` o `WAITING_FOR_QUOTA`. `WAITING_FOR_ASSET` existe en la máquina de estados y el compilador rechaza `asset-extension`. Los nuevos componentes requieren la ruta de revisión de recursos. Las rutas principales también registran `FAILED` y `CANCELLED`. [Estados](../../../src/apve/modules/production/domain/workflow.py#L5) · [Recuperación](../../../src/apve/modules/production/adapters/persistence.py#L1262) · [Operación de presupuesto](../../../src/apve/modules/intelligence/adapters/persistence.py#L79)
- **Reparación audiovisual.** La validación de catálogo, acciones, props y datasets permite corregir exactamente una escena inválida. Dos escenas inválidas, cambios de alcance o una corrección inválida se bloquean. El planificador secuencial puede reintentar una **reserva local rechazada** con un catálogo menor antes de invocar al proveedor. Un fallo entre una respuesta remota y el cierre confirmado de la reserva sigue siendo una ventana de incertidumbre. [Validación y reparaciones](../../../workers/creative/src/plan.ts#L30) · [Reserva y reporte](../../../workers/creative/src/budget.ts#L34)

## Matriz para la refactorización

| Área | Estado observado | Evolución dentro de la ruta existente |
| --- | --- | --- |
| Orquestador, contratos, Outbox/Inbox, leases y plan versionado | Implementados. `ProductionStore` concentra bastante lógica de proceso en el adaptador actual. | Reusar DTO, trabajos y persistencia. Definir pasos y responsabilidades de aplicación y extender checkpoints donde haya evidencia de recuperación. |
| Narrativa, StoryBeats, SceneRequirements, guion y audio | Implementados. Audio se ejecuta después de aprobación y la composición trabaja con estimaciones. Las correcciones y alineación son reutilizables. | Extender `creative.narrative` y usar la salida de audio como insumo temporal cuando corresponda. Incorporar Claims Ledger con referencias verificables. |
| Router y skills | Parciales. Router de recursos contextual y determinista. El catálogo fusiona candidatos por requisito en una lista global y la ruta secuencial no prepara skills. | Extender el selector existente por tarea/requisito, presupuesto y versión. Reutilizar `RoutingPolicy`, el índice de skills y el mismo Catálogo. |
| Dirección audiovisual Global-to-Local, Scene Recipes y Creative Brain | Parciales o ausentes. Existe composición sobre narrativa fijada, clips, cámaras, transiciones y reparación localizada. Carece de contratos ejecutables de receta, plan global y recuperación general. | Separar decisiones dentro de `creative.compose`, conservando el handoff y el contrato de salida a escena. |
| Motor procedural audiovisual | Implementado para catálogo finito. Componentes React/Remotion, mundos y cámara Three.js, datos, personajes y tipografía. La conformidad con la extensión cinematográfica externa queda pendiente. | Reusar [component-registry](../../../packages/component-registry/src/catalog.ts), [visual-3d](../../../packages/visual-3d/src/index.tsx), [composiciones](../../../packages/video-compositions/src/index.tsx) y `compilePlan`. Mantener revisión de recursos nuevos. |
| Verificación artística, aprendizaje y observabilidad | Quality técnico y diagnósticos de Studio implementados. Revisión artística del proveedor definida como puerto inactivo. Falta evaluación creativa, conocimiento extraído gobernado y vista por etapa con evidencia de coste/calidad. | Reusar Quality, Analytics, reservas, SSE y Studio. Proyectar desde eventos existentes y exigir procedencia y revisión para extraer conocimiento. |

**Duplicidades y límites.** `route_scene` hace una selección por requisitos a partir del registro, seguida de recorte y filtro defensivo en TypeScript. Esas capas cumplen tareas distintas. El catálogo JSX y `builtin_resources.json` son representaciones enlazadas por huella, con la exportación del registro como puente existente. El parser narrativo, los codecs estrictos y `compilePlan` también validan en fronteras diferentes. Los dos proveedores narrativos implementan el mismo puerto. Los prompts y las skills monolíticas sí repiten reglas de alcance, datos y composición. Se propone revisar esa superposición antes de ampliar los contextos. El registro existente de reservas pertenece a Intelligence, y el harness simula su interfaz sin crear tablas ni otro presupuestador de producción. [Exportación de Registry](../../../scripts/export-registry.mts) · [Huella de componentes](../../../packages/component-registry/src/fingerprints.ts) · [Intelligence](../../../src/apve/modules/intelligence/public.py)

## Diferencias con la documentación anterior

| Fuente previa | Comportamiento observado |
| --- | --- |
| Auditoría general histórica, fila del Registro | La ausencia de `route_scene` en el flujo descrito quedó superada. Compose envía `sceneRequirements` al router y usa sus versiones elegibles para ordenar candidatos. [Auditoría histórica](../production-workflow/README.md#L81) · [Integración actual](../../../src/apve/bootstrap/api.py#L769) |
| Fase correctiva de disponibilidad (04) | La ruta creativa entonces descrita como una consulta a Codex convive hoy con el paso narrativo, el camino determinista de guion definitivo y el proveedor narrativo ChatGPT. Se conservan modos, rutas de readiness y aprobación. [04](../production-workflow/04-production-readiness.md) · [Arranque](../../../src/apve/modules/production/adapters/persistence.py#L860) |
| Parametrización (05) y narrativa (06) | La plantilla parametrizada sigue siendo determinista. La materialización que seguía al plan monolítico también se ejecuta antes de componer en Asistido secuencial. La compatibilidad con trabajos antiguos queda explícita en 1.0.0/1.2.0. [05](../production-workflow/05-template-parameterization.md) · [06](../production-workflow/06-narrative-pipeline.md) · [Plan de narrativa](../../../src/apve/modules/production/application/creative_handoff.py#L83) |
| Proveedores (07), «implementación OAuth/Responses pendiente» | Los adaptadores de acceso, intercambio y Responses ya existen, con mocks de streaming y autenticación. Permanece pendiente la autorización verificable y una inferencia por proveedor en condiciones aprobadas. [07](../production-workflow/07-creative-providers.md#L11) · [Pruebas ChatGPT](../../../workers/creative/test/chatgpt.test.ts) · [OAuth](../../../src/apve/bootstrap/chatgpt.py#L283) |

Los resultados actuales y los históricos se distinguen en [verificaciones](verification.md) y en el [manifiesto de referencia](baseline.md). La evidencia de contratos, enrutamiento y recuperación con dobles respalda esos mecanismos locales. La calidad de salida y la disponibilidad de un proveedor real quedan pendientes de CP-05 y de autorización explícita.
