# Worker creativo con Codex

APVE Generator usa el SDK oficial de Codex 0.172.0 y su CLI de la misma versión. Asistido admite un turno narrativo y otro audiovisual cuando hacen falta. Cada trabajo usa un directorio temporal y una sesión propia. Una reparación audiovisual localizada reutiliza la sesión del trabajo. Los planes históricos conservan su ruta y Manual y Plantilla funcionan sin inferencia. [Documentación oficial de Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)

## Windows

Desde la raíz de APVE, usa un directorio absoluto fuera del repositorio con acceso restringido a la cuenta operadora. El entorno local usa la sesión de la CLI de APVE bajo `C:/Users/EULER/.codex-apve`. Los scripts cargan la configuración local de `.env` para API, RabbitMQ y almacenamiento compartido.

```powershell
$env:APVE_CODEX_HOME = Join-Path $env:USERPROFILE '.codex-apve'
pnpm --filter @apve/creative-worker codex:status
# Para iniciar sesión o reconectar cuando corresponda
pnpm --filter @apve/creative-worker codex:login
# Arrancar el consumidor en el host del worker
pnpm --filter @apve/creative-worker dev
# Para desconectar de forma explícita, con el worker detenido
pnpm --filter @apve/creative-worker codex:logout
```

`APVE_NARRATIVE_PROVIDER` fija el valor predeterminado del backend. El valor operativo del entorno es `CODEX_SDK`. `APVE_CODEX_MODEL` y `APVE_CODEX_REASONING_EFFORT` son opcionales. El timeout de cada turno se fija mediante `APVE_CODEX_TIMEOUT_SECONDS` y la concurrencia del proceso con `APVE_CODEX_CONCURRENCY`. Sus valores predeterminados son 120 y 1. El presupuesto del brief limita además la concurrencia y el consumo por producción. La CLI instalada globalmente puede tener otra versión. APVE usa la versión empaquetada y valida cualquier sustitución mediante `APVE_CODEX_EXECUTABLE`.

## Docker

El Compose de APVE ejecuta RabbitMQ, API y Studio. El worker creativo de este despliegue se inicia nativamente en Windows. Su directorio de sesión permanece en el host. Aplica la migración contra la base lógica APVE y el servidor cuyo identificador verificaste en el runbook de PostgreSQL.

```powershell
docker compose -f compose.yaml -f compose.backend.yaml build api studio
docker compose -f compose.yaml -f compose.backend.yaml run --rm --no-deps migrate
docker compose -f compose.yaml -f compose.backend.yaml up --wait -d --no-deps api studio
```

[Verificación de la instancia PostgreSQL APVE](postgresql.md)

El SDK recibe un entorno reducido, un perfil de permisos de solo lectura limitado al directorio creativo y un agente con herramientas de terminal y red deshabilitadas. El cliente de Codex conserva su propia conectividad de autenticación. El directorio de trabajo contiene el brief, el catálogo reducido, el esquema de salida y una copia efímera de las skills seleccionadas por el registro. El operador puede auditar el perfil según el soporte de su plataforma. [Perfiles de permisos de Codex](https://learn.chatgpt.com/docs/permissions).

Cada turno OAuth reserva su autorización mediante el lease y el fencing token del trabajo. PostgreSQL serializa las reservas y aplica `maxCalls` al conjunto de trabajos de la producción, incluidas las reparaciones y las reservas cuyo resultado haya quedado incierto. También controla tiempo, concurrencia y candidatos. El worker envía la reserva sin estimación previa y registra los tokens observados cuando el proveedor entrega el recibo. `WAITING_FOR_AUTH` representa una sesión ausente o no válida y `WAITING_FOR_QUOTA` representa un límite del presupuesto o de la cuenta. Los clientes anteriores que todavía envían estimaciones y los benchmarks históricos conservan su política de contexto.

Las skills originales viven en `backend/skills/` y el registro describe activaciones y alcance. La CLI las descubre en el directorio temporal `.agents/skills`. El upstream oficial para desarrollo Remotion es `remotion-dev/skills` en `a3f4098a2afd0e13f6a6f8c8760e275f75457ea9`. Su entrada `remotion-best-practices` declara la versión 4.0.547. El árbol y la ficha del repositorio revisados carecen de licencia declarada. La instalación oficial de desarrollo sigue disponible al operador bajo los términos aplicables del proveedor. [Guía de skills de Remotion](https://www.remotion.dev/docs/agents/skills) · [Commit oficial](https://github.com/remotion-dev/skills/tree/a3f4098a2afd0e13f6a6f8c8760e275f75457ea9).

## Prueba real controlada

Ejecuta una prueba real solo con autorización expresa para consumir el plan de la cuenta. Comprueba primero la sesión con `codex:status` y el estado de ambos consumidores en **Configuración → Proveedores creativos**. Crea un Asistido en un proyecto de prueba, elige Codex SDK y usa **Revisión obligatoria**. Un prompt breve sin guion debe generar dos operaciones. Un guion literal, sin prompt ni descripción adicionales, debe generar solamente la operación audiovisual. Deja el resultado en **Plan validado** y verifica las reservas y `usage.json`. Las pruebas automatizadas usan simulaciones.

## ChatGPT para la narrativa de una producción Asistida

La ejecución personal en local usa la integración oficial Sign in with ChatGPT con una cuenta Plus o Pro elegible. La sesión de Codex SDK usa su propio directorio y autorización. [Registro y autorización oficial](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)

1. Abre Studio en `http://127.0.0.1:3001`, entra a un proyecto y selecciona **Configuración → Proveedores creativos → Continuar con ChatGPT**.
2. En la nueva pestaña, selecciona la cuenta y el espacio de trabajo y autoriza el uso del plan para APVE Generator. Vuelve a Studio y verifica la cuenta y la disponibilidad del catálogo. Usa **Actualizar estado** si el panel todavía muestra el estado anterior.
3. Crea una producción **Asistida**, elige el proveedor narrativo y selecciona el modelo y nivel de razonamiento. Al elegir **ChatGPT** puedes configurar también el modelo de Codex SDK para la composición. Al elegir **Codex SDK** su selección se aplica a ambas etapas creativas. Las opciones se guardan en la producción y pueden ajustarse en Studio antes de generar otro plan. Un guion definitivo sin instrucciones complementarias omite el turno narrativo. Renderizar un plan vigente omite ambos turnos.
4. Comprueba en Analítica el registro de la llamada de ChatGPT y el de la composición de Codex SDK. Las pruebas de este cambio simulan el proveedor y se detienen antes del render.

La API emplea un callback HTTP en `127.0.0.1`, verifica la identidad firmada y el consentimiento, y conserva una conexión local del operador. Docker guarda la sesión en el volumen privado `chatgpt-credentials`. Para una API nativa, configura un `APVE_CHATGPT_CREDENTIAL_DIR` absoluto y privado fuera del repositorio y un `APVE_CHATGPT_CALLBACK_ORIGIN` que coincida con la URL de la API visible para Studio. Mantén una sola instancia de API por almacén de credenciales para serializar la rotación del token. Desde Studio se puede desconectar la sesión y volver a conectar la cuenta registrada.

La comprobación consulta el catálogo de modelos de la cuenta sin hacer inferencia. Studio muestra los modelos visibles en el catálogo y exige una selección para iniciar narrativa con ChatGPT. El menú de razonamiento ofrece los niveles del modelo compatibles con `reasoning.effort` en Responses. **Predeterminado del modelo** delega el nivel a ChatGPT. APVE comprueba la selección al iniciar el trabajo y al emitir acceso al Creative Worker. La narrativa utiliza Responses con salida estructurada y registra su uso con el presupuesto de APVE. [Catálogo e inferencia](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) · [Razonamiento en Responses](https://developers.openai.com/api/docs/guides/reasoning)

El catálogo de Codex SDK viene del `model/list` de la CLI autenticada del Creative Worker. El selector ofrece los niveles compatibles con los turnos acotados de APVE. El proceso mantiene desactivada la delegación automática. [Protocolo de Codex App Server](https://learn.chatgpt.com/docs/app-server) · [Niveles de Codex](https://learn.chatgpt.com/docs/models)

La configuración de un proyecto guarda el plan del borrador, la apariencia y la voz del Inspector. El modo, el audio importado, las entradas creativas y los modelos se configuran en cada producción. Los datos de las configuraciones antiguas quedan en su registro histórico. APVE recupera la voz local antigua del borrador cuando corresponde.

Verificación reproducible en `backend/tests/test_chatgpt_auth.py`, `backend/tests/test_production_integration.py`, `backend/workers/creative/test/chatgpt.test.ts` y `frontend/tests/flows.spec.ts`. El catálogo de una cuenta conectada se puede comprobar desde Studio. Una prueba de inferencia con esa cuenta requiere autorización expresa para consumir el plan. La integración local conserva un único registro de cuenta y espacio de trabajo por instalación.
