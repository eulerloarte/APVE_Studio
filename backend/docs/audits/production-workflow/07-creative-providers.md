# Integración de proveedores creativos

## Diagnóstico y alcance

El worker creativo ya usaba el SDK oficial de Codex y la CLI para comprobar sesión y cuota. Una sola operación `creative.plan` proponía la narrativa y la composición. El pipeline de F04 construía la revisión narrativa al guardar el Creative Plan, después de la selección de recursos. Los reintentos creativos comenzaban por el plan completo. Studio mostraba la política de ejecución y carecía de selección y diagnóstico independiente del proveedor. [Pipeline F04](06-narrative-pipeline.md)

El repositorio contiene `route_scene`, búsqueda de recursos aprobados y validación de composición. El router devuelve referencias de versiones y faltantes. El workspace carece de un contrato ejecutable de Scene Recipes, de evidencia de un flujo F05 completo y de `MASTER_SPEC.md`. Se usaron las restricciones de `AGENTS.md`, el mapa de contextos, los contratos y la auditoría vigente. El router orienta y reduce los candidatos sin fabricar recetas ni capacidades. [Mapa de contextos](../../architecture/context-map.md)

## Elegibilidad y capacidades

El despliegue comprobado expone Studio y API en el loopback local. Sign in with ChatGPT distingue el registro del cliente y la identidad del permiso para usar el plan. APVE carece de un registro validado y de un consentimiento verificable con el alcance `chatgpt.tokens.use.direct`. La sesión dedicada de Codex se verificó por separado y el proveedor narrativo ChatGPT permanece deshabilitado con un diagnóstico explícito. La fase deja pendiente implementar el intercambio OAuth y el adaptador Responses al acreditarse esa autorización. [Sign in with ChatGPT](https://developers.openai.com/siwc) · [ChatGPT Plan Usage](https://developers.openai.com/siwc/token-sharing-open-source) · [Registro y consentimiento](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)

| Capacidad | Codex SDK | ChatGPT Plan Usage en APVE |
|---|---|---|
| Proponer narrativa estructurada | Habilitada en el worker. Valida contra `creative-narrative`. | Rol narrativo disponible para simulación del puerto. Integración de cuenta sin autorización verificada. |
| Componer escenas | Habilitada sobre la revisión narrativa y el catálogo aprobado. | El puerto narrativo carece de operaciones audiovisuales. |
| Reparar | Una escena localizada en la misma sesión audiovisual, sujeta al presupuesto. | La reparación audiovisual corresponde a Codex SDK. |
| Revisión visual | Método del adaptador conservado. La ejecución ordinaria deja la función desactivada. | Capacidad fuera del rol narrativo. |
| Verificar disponibilidad | CLI fijada, lectura oficial de cuenta y cuota, consumidor y reporte del worker. | Diagnóstico explícito de elegibilidad y consentimiento pendientes. |

Documentación de la ruta condicional. El token OAuth autorizado permite consultar los modelos de la cuenta y usar `POST /v1/responses` en el endpoint público, con `store=false`, `stream=true` y confirmación de `response.completed`. El uso de formatos estructurados depende de las capacidades del modelo. La credencial de Codex permanece en su sesión independiente. [Modelos e inferencia](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) · [SDK oficial](https://learn.chatgpt.com/docs/codex-sdk)

## Diseño y trazabilidad

- Studio permite elegir el proveedor en Asistido y guardarlo como preferencia del proyecto. La API fija la configuración efectiva en el Production Brief. Un cliente externo puede enviar `narrativeProvider` en el alta. La elección y la configuración efectiva se conservan junto a la producción. Los procesos de API configurados desde el entorno aplican el valor predeterminado aunque el cliente omita la selección.
- Una entrada que requiere interpretación encola `creative.narrative`. El worker recibe fuentes autorizadas y segmentos, sin catálogo audiovisual. El orquestador verifica la propuesta, conserva el guion dado, materializa F04 y guarda el resultado en PostgreSQL. Los guiones definitivos sin prompt ni instrucciones visuales adicionales usan distribución determinista. El plan vigente puede reutilizarse por la ruta existente.
- El orquestador encola `creative.compose` después de persistir la narrativa. El worker recibe el plan narrativo y un catálogo contextual. El esquema enviado al SDK solicita únicamente el identificador, la cámara, las transiciones, las anclas, el entorno y las capas de cada escena. El orquestador conserva los StoryBeats, requisitos, restricciones y segmentos y valida las referencias de la composición. La cola propia impide que un worker anterior reciba por error un trabajo de la ruta nueva.
- La revisión narrativa usa como clave la producción, la versión objetivo del plan y el hash del contexto. Un reintento tras cuota, sesión o fallo de composición recupera el resultado válido. Outbox, Inbox y fencing limitan la publicación y la aceptación duplicadas. Un fallo del proceso entre completar una llamada remota y confirmar el resultado local sigue siendo una ventana de incertidumbre.
- Cada reserva registra operación, identificador local, trabajo, intento, duración, resultado, modelo y sesión cuando el SDK los expone. El presupuesto distingue planificación narrativa, composición y reparación. Consumo o coste creativo no observado se expresan con `null`. Las políticas de revisión obligatoria y continua conservan su autoridad después de validar el plan final.
- Las producciones anteriores sin configuración efectiva conservan el consumidor `creative.plan` histórico. Manual y Plantilla conservan sus rutas deterministas. La migración `0008` agrega el registro narrativo y admite la operación en el presupuesto. La reversión de esquema se bloquea si existen narrativas o reservas nuevas, para conservar datos.

[Autenticación](07-provider-auth.mmd) · [Arquitectura](07-provider-architecture.mmd) · [Secuencia de los dos proveedores](07-provider-sequence.mmd)

## Archivos y decisiones

| Archivos | Cambio |
|---|---|
| `backend/contracts/schemas/{creative-narrative,creative-provider-settings,production-brief,production-job,usage-report}.schema.json` y derivados | Contratos de propuesta, selección efectiva, etapa narrativa y coste desconocido. |
| `backend/src/apve/modules/production/{application/creative_handoff,application/dto,domain/workflow,adapters/persistence,adapters/tables}.py` | Configuración protegida, revisión narrativa por contexto, etapa reanudable y ensamblaje con composición. |
| `backend/migrations/versions/0008_creative_narratives.py`, módulo Intelligence y paquete Messaging | Registros transaccionales, operación narrativa en el presupuesto, fencing, entrega y concurrencia del worker. |
| `backend/src/apve/bootstrap/{api,config,readiness}.py`, adaptador de Registry, preferencias de Projects | Estado público del proveedor, configuración de arranque, candidatos acotados y preferencias por proyecto. |
| `backend/workers/creative/src/{provider,narrative,structured,plan,skills,worker,login,budget}.ts` | Puertos por capacidad, prompts separados, validación del turno completo, versión compatible y controles de sesión. |
| `frontend/src/features/studio/{workspaces,project-tools,studio}.tsx` y API de Studio | Selector, responsabilidades, diagnóstico y acciones reproducibles de conexión. |
| `backend/tests/test_production_integration.py`, `backend/workers/creative/test/providers.test.ts` y `frontend/tests/flows.spec.ts` | Simulación de proveedores, cuota, reanudación, preservación de guion, prueba de aislamiento y navegador. |
| `.env.example`, `compose.backend.yaml`, mapa de contextos, runbook y diagramas de esta fase | Configuración local, arquitectura y verificación reproducible. |

## Validación

En Windows se ejecutó `pnpm --filter @apve/creative-worker codex:status` con el `APVE_CODEX_HOME` dedicado. Pasaron la comprobación de versión de la CLI usada por el adaptador, la autenticación de la cuenta y la consulta de disponibilidad. La prueba consultó metadatos de la sesión y de la cuota. El SDK se ejercitó mediante un doble en las pruebas de inferencia.

| Nivel | Evidencia |
|---|---|
| Arquitectura, tipos y build | `pnpm check` validó la dirección de dependencias, los tipos TypeScript y Python, la construcción de Studio y el empaquetado del backend. |
| Unitarias y contractuales | 124 pruebas Python y 82 TypeScript. Se verificó la paridad de los contratos nuevos, el rechazo de credenciales o capas inyectadas en esos contratos y la separación de instrucciones. |
| Integración aislada | 14 pruebas aprobadas. La ruta de dos etapas conservó el guion literal, guardó la revisión narrativa y recuperó el mismo resultado tras un bloqueo audiovisual por cuota. También se verificó el arranque con guion definitivo y solo consumidor audiovisual. |
| Navegador | 6 flujos aprobados con PostgreSQL y RabbitMQ de prueba y proveedores simulados. Se omitieron 3 flujos condicionales de multimedia y proyectos. |
| Verificación formal y diagramas | TLC recorrió 47.515 estados distintos del modelo acotado de publicación, sin errores. Las etapas creativas nuevas se verificaron con pruebas aisladas. Los nueve diagramas produjeron SVG válido y pasó `pnpm openapi:check`. |
| Despliegue local | Se aplicó `0008_creative_narratives` sobre la base lógica de APVE y se actualizaron API y Studio. Las cinco producciones conservaron su versión y estado. El worker nativo en Windows confirmó disponibilidad de narrativa y composición. El navegador verificó los tres modos, el selector y el diagnóstico de ChatGPT. El registro de reservas creativas siguió en cero. |

La prueba controlada posterior y los comandos del entorno Windows y Docker están en el runbook. El consumo real, la calidad narrativa de una respuesta real, la renovación y revocación de la sesión del operador, la habilitación de ChatGPT Plan Usage y la revisión visual semántica permanecen pendientes. [Configuración y verificación controlada](../../runbooks/codex-creativo.md)
