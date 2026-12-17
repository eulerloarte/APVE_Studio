# CP-01 · Verificaciones y transferencia

La evaluación se hizo sobre el workspace local. La infraestructura ejecutada para pruebas usó `compose.test.yaml`, PostgreSQL y RabbitMQ desechables, credenciales efímeras y la topología existente. Las simulaciones no requieren una cuenta y la API controlada rechaza reservas de inferencia. La migración se limita al entorno de pruebas de esta fase.

## Aceptación automatizada

| Criterio | Evidencia |
| --- | --- |
| DAG acíclico, barrera y dependencia efectiva | La prueba de dominio fuerza un ciclo, rechaza una dependencia ausente o en ejecución y comprueba que el mismo contenido revalidado conserva su huella efectiva. La integración atraviesa T00–T08 con el grafo y el almacén reales. [Dominio](../../../tests/test_creative_pipeline.py) · [Integración](../../../tests/test_production_integration.py) |
| Duplicado y resultado obsoleto | La prueba publica cada resultado dos veces y publica un recibo antiguo antes del válido del reintento. Verifica nueve etapas validadas, una sola revisión de plan, reutilización de narrativa y una revisión fallida de T06 como historial. [Integración](../../../tests/test_production_integration.py) |
| Escena técnica e híbrida | La prueba inspecciona el manifiesto que excluye la skill de datos de una escena técnica y activa la misma skill cuando la escena híbrida pide finanzas y gráficos. La dependencia `video-dsl` se carga una vez. [Pruebas TypeScript](../../../workers/creative/test/context.test.ts) |
| Granularidad, contexto y restricciones | Cuatro shots compatibles forman un lote. Se comprueban cortes por capacidad, continuidad, cantidad y exceso de tokens, el bloqueo de un shot demasiado grande, y la conservación de los datos y restricciones de los lotes aceptados. La reserva simulada impone una sola llamada activa y una reparación por unidad y revisión. [Pruebas TypeScript](../../../workers/creative/test/context.test.ts) |
| Instrucción maliciosa en guion | Se envía el texto como dato dentro del envelope y se compara el bloque de autoridad con un guion normal. El proveedor, las herramientas, los archivos y el presupuesto permanecen bajo control del planificador. La integración también prueba el rechazo de reserva de la API controlada. [Pruebas TypeScript](../../../workers/creative/test/context.test.ts) · [Integración](../../../tests/test_production_integration.py) |
| Manual y Plantilla | El adaptador de prueba devuelve el control antes de preparar contexto o seleccionar un proveedor para ambas modalidades. Las pruebas de producción verifican las rutas deterministas sin consumidores creativos. [Pruebas TypeScript](../../../workers/creative/test/context.test.ts) · [Integración de modos](../../../tests/test_production_integration.py) |

## Comandos y resultados registrados

| Comando | Evidencia |
| --- | --- |
| `pnpm check` | Lint, restricciones de dependencias y tipos aprobados. 137 pruebas Python y 104 TypeScript aprobadas. Studio compiló y se generaron el wheel y la distribución fuente de Python. |
| `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` | Código derivado y OpenAPI de acuerdo con las fuentes. Cuatro nuevos fixtures positivos y negativos cubren contratos compartidos de etapas y unidades. |
| `pnpm --filter @apve/creative-worker exec vitest run test/context.test.ts` | 8 casos de selección, contexto, granularidad, autoridad y presupuesto. |
| `backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1` | 15 pruebas de infraestructura y recuperación aprobadas, con 1 omitida por depender de Studio. |
| `backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio` | 16 pruebas de integración aprobadas. Playwright aprobó 7 flujos de Studio y omitió 3 condicionales de audio/render, revisión de recurso y proyectos narrados. |
| Runner aislado con `PYTEST_ADDOPTS='-k controlled_creative_units'` | Se repitió la integración de T00–T08 tras ajustar la FK con trabajos para conservar el orden histórico de borrado de proyectos. El único caso seleccionado pasó, incluida la eliminación vía API de los checkpoints del proyecto desechable. |
| `pnpm --filter @apve/creative-worker exec tsx benchmark/run.ts --out <archivo-nuevo>` | Los 6 fixtures de CP-00 y los 12 recorridos simulados coincidieron con la evidencia congelada en prompts, skills, hashes de plan/DSL y cobertura. La latencia local varió. [Referencia CP-00](../cp-00/baseline.md) |
| Diagramas Mermaid | El DAG de CP-01 y el diagrama de dependencias de `PLANS.md` pasaron `mermaid.parse` y `mermaid.render` con SVG válido en el verificador local. |

## Archivos y pendientes

- Production conserva sus entradas vigentes y agrega `domain/creative_pipeline.py`, `adapters/creative_checkpoints.py`, la tabla y la migración `0009`. Bootstrap inyecta la capacidad controlada. Messaging conserva el mismo sobre y publica el recibo cuando existe.
- Contratos agrega `creative-work-unit.schema.json` y `creative-stage-artifact.schema.json`, amplía `job-result.schema.json`, y regenera modelos y suites de fixtures. El índice de skills conserva los campos y archivos de la ruta histórica y agrega metadatos contextuales.
- El Creative Worker incorpora `context-skills.ts`, `context-envelope.ts`, `context-providers.ts` y `controlled-context.ts`. `plan.ts` expone el validador de escenas existente para el doble. Su entry point real bloquea unidades de simulación. Las pruebas usan el bridge `test/run-controlled-fixture.ts` desde el recorrido controlado, con el mismo sobre y la misma cola.
- Continúan bloqueados el contraste con `MASTER_SPEC.md` y la extensión cinematográfica ausente. La validación de acceso y cuota de proveedores reales y la revisión de OAuth siguen pendientes. La evidencia de proveedor CP-01 es simulada. La lógica nueva de narrativa, audio, audiovisual, conocimiento y Studio se pospone a sus fases.

La migración se aplicó a la base desechable. La comparación de CP-00 y los cambios de esquemas dejaron la ruta monolítica disponible. Inferencias reales ejecutadas, cero. CP-02 espera inicio explícito.

## Preparación de la activación operativa

Los dobles de CP-01 y su presupuesto simulado viven en `test/controlled-context.ts`. El ensamblador cinematográfico recibe el presupuesto de su llamador. Las pruebas de recuperación y el benchmark de CP-05 siguen usando el presupuesto simulado para reproducir su evidencia. El adaptador OAuth conserva los totales de entrada y salida aunque el proveedor omita el desglose de caché. Si el catálogo de modelos rechaza un token antes de su vencimiento, la API renueva la sesión y repite una vez la consulta del catálogo. La comprobación local cubre vencimiento, rechazo anticipado, rotación y recibos de respuestas incompletas. [Dobles](../../../workers/creative/test/controlled-context.ts) · [Prueba OAuth](../../../tests/test_chatgpt_auth.py) · [Prueba de recibos](../../../workers/creative/test/chatgpt.test.ts)

Pasaron `pnpm check`, la verificación de contratos derivados y el chequeo de tipos del benchmark. En PostgreSQL y RabbitMQ desechables pasaron los tres casos seleccionados de checkpoints de CP-01, recuperación de CP-04 y reutilización de CP-06. El runner retiró sus contenedores y su red.

La activación se había condicionado inicialmente a un techo total de tokens verificable. El acceso OAuth de ChatGPT carece de `max_output_tokens`. Para la operación de APVE, el usuario autorizó conservar las dos sesiones OAuth y usar un máximo de turnos por producción. La validación de CP-05 conserva su propio protocolo. [Límites del acceso por OAuth](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) · [Benchmark](../cp-05/live-benchmark.md)

## Validación real de OAuth y del máximo de turnos

El 15 de diciembre de 2026 se desplegaron la API y Creative con la migración `0012_turn_reservations`. El worker reserva cada turno en PostgreSQL mediante `maxCalls`, sin calcular tokens antes del envío. Las nuevas reservas dejan `context_tokens` en `NULL`. Los recibos conservan los tokens observados y los clientes históricos que envían estimaciones siguen sujetos a los límites previos. Pasaron `pnpm check`, el chequeo de tipos del benchmark y la integración desechable de reservas concurrentes y telemetría.

Antes de iniciar la prueba se solicitó una renovación real de ChatGPT con la API detenida para mantener un solo escritor de credenciales. Se renovaron ambos tokens y se consultaron nueve modelos. Tras reiniciar los servicios se comprobó la disponibilidad de ChatGPT y de la sesión de Codex SDK.

La producción `73f249a4-ab7f-4b47-b7fb-9ed4516db1b4` del proyecto «CP-01 · Validación OAuth» usó Asistido 1.2.0 con revisión obligatoria, un brief sintético y máximo de dos turnos. Alcanzó `PLAN_VALIDATED` con plan v1. La verificación de integridad comparó los SHA-256 locales de la narrativa, el plan y ambos recibos con PostgreSQL.

| Operación | Proveedor | Modelo | Entrada | Salida | Duración del turno |
| --- | --- | --- | ---: | ---: | ---: |
| Narrativa | ChatGPT OAuth | `gpt-6.2-sol` | 1253 | 361 | 8,825 s |
| Composición | Codex SDK con sesión ChatGPT | `gpt-6.2-sol` | 14381 | 145 | 7,606 s |

Una nueva solicitud sobre la misma producción quedó en `WAITING_FOR_QUOTA` con `CREATIVE_BUDGET_EXHAUSTED`, dos reservas totales y plan v1 aún registrado. El bloqueo ocurrió antes de una tercera inferencia. La prueba se realizó entre las 20:06:01 y las 20:06:26 de Lima. Windows mantuvo activa la solicitud temporal de ejecución y el registro del host no mostró suspensiones durante ese intervalo. La corrida probó la ruta Asistido hasta plan validado. Siguen pendientes T00–T08 con audio, su persistencia en producción y el corte de `creative.plan`. [Transición](../cp-05/migration.md)

La evolución posterior de CP-02 conecta los checkpoints editoriales y la voz medida a la composición ordinaria de Asistido 1.3.0. [Orden operativo](../cp-02/README.md#orden-operativo)

## Selector de nichos y compatibilidad

El formulario de Asistido permite seleccionar varios [nichos vigentes](README.md#tipologías-de-nicho). Automático omite `narrativeProfile`. El alta HTTP y los esquemas de salida de los turnos admiten las cuatro etiquetas actuales. Los contratos de lectura conservan los alias de producciones previas y las equivalencias se aplican al contexto y a las consultas de Registry. El límite de inferencia de la ruta operativa sigue expresado en turnos.

`pnpm --filter @apve/contracts run generate`, `pnpm --filter @apve/contracts run check`, `pnpm openapi:generate` y `pnpm openapi:check` completaron la regeneración y su verificación. `pnpm check` pasó lint, arquitectura, tipos, 171 pruebas Python, 136 pruebas TypeScript y las compilaciones de Studio y backend. En Studio, `pnpm --filter @apve/studio run test-e2e` pasó cinco pruebas, incluidas la selección múltiple, la vuelta a Automático y los payloads de alta. Se omitieron cinco casos condicionales del runner de navegador. El runner desechable de PostgreSQL y RabbitMQ pasó los tres casos seleccionados de checkpoints, recuperación cinematográfica y Registry. BC03 y BC06 pasaron con el benchmark secuencial simulado y el protocolo histórico.

| Área | Archivos |
| --- | --- |
| Studio | `frontend/src/features/studio/workspaces.tsx`, `frontend/src/app/globals.css`, `frontend/src/shared/api/client.ts`, `frontend/src/shared/api/generated.ts` y `frontend/tests/flows.spec.ts`. |
| Contratos | `narrative-profile.schema.json`, `narrative-layout.schema.json`, `cinematic-plan.schema.json`, `creative-knowledge.schema.json`, `generated/types.ts`, `openapi.json`, `shared_kernel/contracts.py` y `shared_kernel/_contract_schemas.json`. Se agregó `backend/contracts/src/typologies.ts` y se exportó desde `src/index.ts`. |
| API y Registry | `production/application/dto.py`, `registry/adapters/knowledge.py` y `registry/domain/knowledge.py`. Se agregó `backend/src/apve/shared_kernel/typologies.py`. Las pruebas afectadas están en `test_narration_cp02.py` y `test_production_integration.py`. |
| Creative Worker | `context-envelope.ts`, `context-skills.ts`, `creative-knowledge.ts`, `cinematic-composition.ts`, `structured.ts`, `narrative.ts`, `plan.ts` y el nuevo `typology-guidance.ts`. Se ajustaron `backend/skills/index.json`, `benchmark/sequential.ts` y los fixtures y pruebas de contexto y cine. |
| Documentación | `AGENTS.md`, `README.md`, `MASTER_SPEC.md`, `PLANS.md`, el README de contratos, el runbook de Generator, la auditoría de Nueva producción, los README de CP-01 a CP-06 y el README del benchmark. |
