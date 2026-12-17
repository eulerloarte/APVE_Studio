# Modos, enrutamiento y disponibilidad de producción

## Causas raíz y correcciones

| Hallazgo | Causa | Corrección |
|---|---|---|
| H2 | El render directo fijaba `MANUAL`. El alta de una copia de plantilla repetía esa conversión y perdía la referencia de versión. | Studio envía el modo elegido. El alta puede guardar el brief y el plan inicial en una transacción. Distingue generar, reutilizar y renderizar, registra el origen por versión y conserva la referencia de plantilla. |
| H3 | La API comprobaba su conexión al broker. Podía aceptar trabajos con colas sin bindings o sin consumidores capaces de ejecutarlos. | El orquestador comprueba la ruta efectiva dentro de la operación de arranque o reintento, antes de crear trabajos. Studio muestra el requisito que falta y la acción para resolverlo. |
| H5 | Asistido y Automático compartían el avance inmediato desde planificación. | Asistido incorpora `REVIEW_REQUIRED` por defecto y `CONTINUOUS` como opción. La aprobación corresponde a una versión concreta. El cambio de política guarda una revisión de producción y conserva la versión y el contenido del plan. |

La evidencia de origen se conserva en la [auditoría](README.md). El [diagrama Mermaid](04-routing-readiness.mmd) representa la ruta corregida.

## Comportamiento

- **Manual** usa el plan aportado o editado. **Plantilla** usa la versión fijada y sus parámetros. Para plantillas de proyecto, Studio envía una copia de la revisión seleccionada y registra su versión en el brief. **Asistido** solo programa una consulta a Codex cuando se elige generar. Las producciones asistidas nuevas usan la guía narrativa existente con ambas políticas, dentro del presupuesto de Asistido. El planificador toma el título, el guion, los datos y la duración objetivo de las entradas explícitas.
- Un plan nuevo asistido queda en `PLAN_VALIDATED` con revisión obligatoria. Studio puede editar el plan y solicita aprobación indicando la versión de la producción y del plan. El orquestador registra la aprobación y encola el siguiente trabajo en la misma transacción. Al cambiar la política de un plan guardado a continua, Studio ofrece renderizar esa misma versión. En ejecución continua se vuelve a comprobar la disponibilidad audiovisual al recibir el plan. Si esa ruta dejó de estar disponible, se conserva el plan y se registra el diagnóstico.
- El arranque verifica acceso a PostgreSQL, conexión a RabbitMQ, colas, bindings y consumidores para los trabajos requeridos y para la recepción de resultados. Audio local requiere Piper y el perfil elegido. La alineación requiere FFmpeg, WhisperX y los modelos locales. La narración importada sin guion requiere transcripción. La generación con revisión comprueba la ruta creativa primero y la audiovisual al aprobar.
- Los workers publican su disponibilidad mediante el token interno existente. La API coteja el identificador con la suscripción de RabbitMQ y caduca los informes a los 50 segundos. Todos los consumidores elegibles de una cola requerida deben anunciar capacidad porque el broker puede entregar el trabajo a cualquiera de ellos. El worker creativo consulta el tipo de cuenta y los límites de cuenta de Codex. [Protocolo de Codex App Server](https://learn.chatgpt.com/docs/app-server#account-and-authentication) · [API de gestión de RabbitMQ](https://www.rabbitmq.com/docs/http-api-reference)
- El despliegue local de la API usa el endpoint de gestión de RabbitMQ del mismo vhost. Para un puerto de gestión distinto, configura `APVE_RABBITMQ_MANAGEMENT_URL`. Arranca los workers requeridos con las rutas de almacenamiento compartido, la URL y el token internos de APVE. La creación y la edición de borradores dependen de PostgreSQL y de la validación de los datos.

## Compatibilidad

Las altas usan workflow `1.1.0` y requieren una acción explícita en arranque y reintento. El workflow `1.0.0` sigue aceptando esas peticiones con cuerpo vacío. Los briefs históricos de producción conservan `AUTOMATIC`, el comportamiento continuo y el presupuesto histórico. Las preferencias históricas del proyecto se leen como Asistido continuo. Las producciones Asistido anteriores con política implícita conservan el avance continuo. Los planes, las ejecuciones y los artefactos se conservan en su esquema actual. La fase usa los campos JSON y eventos existentes y prescinde de una migración de datos. Una reversión de la aplicación después de crear nuevos briefs requiere un lector que acepte `executionPolicy`.

## Archivos modificados

| Área y archivos | Motivo |
|---|---|
| Studio · `workspaces.tsx`, `studio.tsx`, `render-plan.ts`, `shared/api/client.ts` | Selección de tres modos, origen y acciones explícitas, edición de política, aprobación y diagnósticos. |
| Contratos · `production-brief.schema.json`, `contracts/generated/{types,schemas}.ts`, `shared_kernel/{contracts.py,_contract_schemas.json}`, `contracts/openapi.json`, `shared/api/generated.ts` | Política compartida, contrato de alta, acciones tipadas, respuestas de disponibilidad y compatibilidad de lectura. |
| Production · `dto.py`, `workflow.py`, `persistence.py`, `public.py` | Política efectiva, creación atómica con plan, rutas y aprobación por revisión, control previo y conservación del resultado creativo. |
| Projects · `application/config.py` | Normalización en lectura de preferencias históricas y persistencia opcional de la política. |
| API e infraestructura · `bootstrap/{api,config,readiness}.py`, `messaging/{rabbit,worker}.py`, `packages/messaging/src/index.ts`, `.env.example`, `compose.backend.yaml`, `compose.test.yaml` | Inspección de topología, registro autenticado y temporal de workers, configuración de gestión y aislamiento de pruebas. |
| Workers · `workers/creative/src/{worker,provider,plan,skills}.ts`, `workers/rendering/src/worker.ts`, `workers/audio/main.py`, `modules/audio/public.py`, `workers/quality/run.py` | Informes de operación y comprobaciones del proveedor y de requisitos locales. Conservación de entradas explícitas y uso de la guía narrativa en planificación. |
| Pruebas · `backend/tests/test_{contracts,creative_budget,production_audio_settings,production_integration,project_management}.py`, `workers/creative/test/{availability,creative}.test.ts`, `frontend/tests/flows.spec.ts` | Contratos, simulación del proveedor, acceso aislado a PostgreSQL y RabbitMQ, compatibilidad histórica y flujos desde navegador. |
| Evidencia · `evidence/run-readiness-integration.ps1`, `evidence/verify-diagrams.mjs`, `04-routing-readiness.mmd`, este informe y su enlace en `README.md` | Reproducción del entorno de pruebas y del diagrama actualizado. |

## Verificaciones y límites

Los servicios de integración usan credenciales desechables y el proyecto Compose se retira al terminar. La prueba de navegador integrada usa el Production Orchestrator real y consume los comandos creativos y de compilación con workers simulados. Se detiene en `COMPILING`.

| Verificación | Resultado |
|---|---|
| Repositorio | Lint, arquitectura, comprobación de tipos y builds aprobados. Pasaron 100 pruebas unitarias y contractuales Python y 70 pruebas TypeScript, incluidas 51 de contratos y 11 del worker creativo. |
| Contratos generados | JSON Schema, modelos derivados, OpenAPI y tipos de Studio verificados con los comandos de comprobación del repositorio. |
| Integración aislada | 11 pruebas aprobadas. Cubren consumers y bindings, determinismo ante un fallo de Codex, bloqueo por versión de plan, continuación, caída entre etapas y trazabilidad histórica. |
| Navegador | 5 pruebas aprobadas y 3 omitidas por configuración. El caso integrado siguió el plan simulado desde Studio hasta RabbitMQ y comprobó un comando creativo y un comando de compilación para su producción. |
| Diagrama | Mermaid validó y renderizó el SVG de los cuatro diagramas de la auditoría. El diagrama histórico de estados sigue cubriendo los 21 estados del dominio. |

```powershell
pnpm bootstrap
pnpm --filter @apve/contracts run check
pnpm openapi:check
pnpm check
pwsh -NoProfile -File backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio
node backend/docs/audits/production-workflow/evidence/verify-diagrams.mjs
```

El verificador de diagramas usa Chromium y la distribución de Mermaid preparada en la auditoría. Si está en otra ubicación, indica su ruta con `APVE_AUDIT_MERMAID_JS`.

Quedan pendientes la comprobación con una sesión de ChatGPT autorizada y la generación real de audio y MP4. El motor de plantillas sigue aplicando los parámetros admitidos por cada versión, con las limitaciones que documenta H1. La disponibilidad describe la topología y el estado informado en el momento de la comprobación. Una caída posterior sigue el manejo existente de reintentos y fallos. Los informes de workers se mantienen en la instancia de API del despliegue actual y se renuevan después de un reinicio. El Render Worker verifica el navegador si se configuró un ejecutable explícito. La preparación por defecto sigue a cargo de Remotion durante el render.
