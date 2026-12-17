# Anexo de payloads de Nueva producción

Los ejemplos llevan su procedencia. Las capturas de pruebas usan contenido sintético. Los ejemplos reconstruidos usan referencias ficticias. Las trazas históricas conservan métricas y referencias necesarias para explicar las transformaciones, con identificadores de trabajo omitidos en los extractos.

## 1. Navegador → API

[Captura de los 16 casos y extras](evidence/frontend-http.json). Cada fila incluye las llamadas HTTP completas en orden. Las variantes Prompt y Descripción tienen las mismas claves y difieren en el texto. Guion ocupa `script`. Datos ocupa `datasets`. `inputKind` solo aparece en el guardado de preferencias.

**UI, Automático × Guion con voz local.** Este es el cuerpo observado de `POST /api/v1/productions` con la API del navegador interceptada.

```json
{
  "projectId": "10000000-0000-4000-8000-000000000001",
  "brief": {
    "schemaVersion": "1.0.0",
    "topic": "Auditoría audiovisual",
    "objective": "Explicar una mejora",
    "audience": "Equipo de prueba",
    "language": "es-PE",
    "mode": "AUTOMATIC",
    "audioMode": "generated",
    "targetDurationSeconds": 72,
    "voiceProfileId": "es_ES-davefx-medium",
    "script": "Un pequeño cambio puede ahorrar energía."
  }
}
```

**UI, campos añadidos sobre la base.**

| Variante | Clave y ejemplo de valor | Acción auxiliar |
|---|---|---|
| Prompt | `"narrativeDescription": "Propón tres escenas y muestra un contador."` | — |
| Descripción | `"narrativeDescription": "Abre con el problema, explica el ahorro y cierra con un consejo."` | — |
| Guion | `"script": "Un pequeño cambio puede ahorrar energía."` | El perfil llega únicamente si se genera voz. |
| Datos | `"datasets": [{"id":"audit-energia",…}]` | JSON local o `POST /api/v1/analytics/datasets/import` multipart con `file`, `title`, `source`. Regresa un Dataset, que se inserta en el brief. |
| Plantilla original | `"template": {"componentId":"template.technology","version":"2.0.0"}` | El cliente no guarda un plan. |
| Manual / plantilla propia | `"mode": "MANUAL"` | POST adicional `{expectedVersion: 1, plan: CreativePlan}`. Los datos se copian al plan cuando llegaron desde esa entrada. |
| Audio importado | `"audioMode": "imported", "importedAudio": ArtifactReference` | `POST /api/v1/media/uploads`, multipart con `file` y `project_id`. Referencia incluida por el cliente tras upload, reconstruida para este anexo. |
| Guardar configuración | `{expectedRevision,plan,preferences,skin}` | `PUT /api/v1/projects/{id}/config`. Las preferencias incluyen UI `mode`, `inputKind`, `content`, `templateId`, datos y audio disponibles. |

Tras crear y guardar el plan cuando corresponde, `POST .../start` no envía cuerpo. Las acciones de retry/cancel siguen el mismo patrón de ruta. Un archivo adjunto válido no implica que el plan lo utilice.

## 2. FastAPI → PostgreSQL

[Validación real de FastAPI con almacén sustituido](evidence/fastapi-template.json) · [captura completa del entorno ISO](evidence/isolated-http-amqp.json).

La ruta recibe `ProductionCreate(project_id, brief)`. Pydantic verifica primero el JSON Schema canónico y normaliza los nombres internos. `brief.wire()` emite camelCase y excluye campos ausentes. Se persiste como JSONB en `production.productions.brief`, junto al estado y versiones. El plan se guarda en otra tabla, con `planVersion` en el documento. En modo creativo, hasta que llegue un plan válido, el registro tiene `plan_version=0` y la columna `plan` aparece como `null` en la captura de auditoría porque la consulta no encuentra una fila.

**ISO, Manual × Prompt, proyección directa de la fila SQL después de start.**

```json
{
  "brief": {
    "mode": "MANUAL",
    "topic": "Auditoría audiovisual",
    "audience": "Equipo de prueba",
    "language": "es-PE",
    "audioMode": "none",
    "objective": "Explicar una mejora",
    "schemaVersion": "1.0.0",
    "narrativeDescription": "Propón tres escenas y muestra un contador.",
    "targetDurationSeconds": 72.0
  },
  "state": "COMPILING",
  "version": 4,
  "plan_version": 1,
  "execution_version": 1,
  "workflow_type": "GENERATOR",
  "snapshot_id": null
}
```

El plan Manual de la captura conserva cinco escenas originales del borrador y mantiene sus propiedades internas. En cambio, `TEMPLATE` persiste la plantilla original resuelta por Python. Un `snapshot_id` nulo en el primer comando de compilación es normal. Se fija al aceptar el DSL compilado.

## 3. Comando y resultado AMQP

**ISO, extracto de un comando real con IDs de auditoría reemplazados por alias.** En la evidencia completa se incluye el sobre publicado por el relay, no una reconstrucción desde la respuesta HTTP.

```json
{
  "exchange": "apve.commands",
  "routingKey": "render.compile.v1",
  "body": {
    "message_id": "msg-audit-01",
    "message_type": "production.job",
    "schema_version": "1.0.0",
    "correlation_id": "corr-audit-01",
    "causation_id": "event-audit-01",
    "production_id": "prod-audit-01",
    "job_id": "job-audit-01",
    "plan_version": 1,
    "execution_version": 1,
    "idempotency_key": "job-audit-01:1",
    "attempt": 1,
    "created_at": "2026-12-06T15:07:06.776Z",
    "payload": {
      "schemaVersion": "1.0.0",
      "id": "job-audit-01",
      "productionId": "prod-audit-01",
      "type": "render.compile",
      "planVersion": 1,
      "executionVersion": 1,
      "productionVersion": 4,
      "snapshotId": null,
      "inputs": []
    }
  }
}
```

El consumidor usa POST `/internal/v1/jobs/{jobId}/lease` con `workerId` y `attempt`. La respuesta contiene `fencingToken`, `expiresAt` y `leaseSeconds`. Luego lee `/input?fencing_token=...`, que entrega `stage`, brief, plan, DSL si existe, `workDirectory` y referencias de artefactos de la ejecución. FastAPI añade `creativeCatalog` en PLANNING y `registrySnapshot` o `registryValidationError` en COMPILING. El token HTTP interno va en cabecera y no se incluye en los documentos de evidencia.

**EST, JobResult reconstruido del contrato y de la rama de render.** El sobre se publica por `apve.events` con routing `production.job-result.v1`. Mantiene correlación, IDs y versiones, cambia `message_type` y origina un nuevo `message_id`, con el comando como `causation_id`. En TS la clave del sobre es `result:<jobId>:<fencingToken>`. El Inbox de Python deduplica por `<jobId>:<fencingToken>`. La referencia de este ejemplo es sintética. Las pruebas ISO existentes publicaron resultados simulados de auth y duplicados a través de RabbitMQ real, y comprobaron su aceptación o descarte.

```json
{
  "schemaVersion": "1.0.0",
  "jobId": "job-audit-final",
  "productionId": "prod-audit-01",
  "planVersion": 1,
  "executionVersion": 1,
  "fencingToken": 1,
  "status": "SUCCEEDED",
  "artifacts": [
    {
      "id": "artifact-audit-final",
      "uri": "jobs/job-audit-final/1/final.mp4",
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
      "mediaType": "video/mp4",
      "byteSize": 1
    }
  ]
}
```

| Job | Archivos y resultado |
|---|---|
| `creative.plan` | `plan.json` y `usage.json` en éxito. Error de autenticación → `WAITING_FOR_AUTH`. Cuota → `WAITING_FOR_QUOTA`. Salida sin reparación viable → `NEEDS_REPAIR`. |
| `audio.generate` | `voice.wav`. Al sintetizar por escenas se puede escribir un índice auxiliar interno de tramos, que no se anuncia como artefacto público por el resultado. |
| `audio.align` | `narration.wav`, `alignment.json`, `captions.json`, `audio.json` y mezcla si la canalización recibe pistas adicionales. El worker integrado llama a la canalización sin pistas adicionales. |
| `render.compile` | `compiled.json` con Render Manifest embebido. Error de lógica de compilación es `FAILED` con diagnóstico, por ejemplo `TRANSITION_BOUNDS`. |
| `render.preview` / `render.final` | `preview.mp4` / `final.mp4`. Se reportan tamaño, MIME, URI y hash. |
| `quality.validate` | `quality.json`. Un JobResult `SUCCEEDED` confirma el cálculo, aun cuando el reporte tenga `status:"failed"`. El reporte gobierna la transición de dominio. |

**ISO, resultado aceptado.** El nodo `syntheticCreativeResult` contiene el sobre `JobResult` efectivamente publicado para una producción asistida y la respuesta real de `GET /input` con 12 candidatos. La auditoría escribió un `plan.json` sintético en el almacenamiento temporal, arrendó el job y publicó el resultado con referencias verificables. FastAPI guardó la nueva revisión y avanzó a `COMPILING`. Esta prueba separa el procesamiento del resultado de la calidad de un plan producido por Codex. [Resultado y contexto ISO](evidence/isolated-http-amqp.json)

## 4. Contexto y respuesta creativa

**SIM.** [Ocho prompts, esquemas y planes normalizados](evidence/creative-provider-fixture.json). El proveedor simulado captura exactamente el string y los esquemas construidos por el planificador local. Su catálogo es una muestra de dos componentes del registro incorporado, no el catálogo de una producción real. Los ocho planes de origen son fixtures para validar transformaciones. No acreditan que Codex haya tomado esas decisiones.

La llamada `runStreamed(input,{outputSchema,signal})` usa una instrucción fija más JSON de `{brief,catalog}`. El catálogo reducido entrega id, versión, descripción, capacidades, acciones y esquema de propiedades. `worker.ts` crea `AGENTS.md` efímero, copia skills habilitadas en `.agents/skills`, escribe `brief.json`, `catalog.json` y `output.schema.json`. El archivo de voz importado no se remite al proveedor. El thread usa perfil de solo lectura y bloquea herramientas. Antes de llamar se verifica la sesión ChatGPT y se reserva presupuesto mediante el lease.

La proyección vuelve obligatorias las claves opcionales y admite `null` para ellas. `props` abiertos se transportan como JSON serializado en un string. Al deserializar se quitan campos opcionales nulos, se reconstruyen objetos y se verifica el contrato completo. Después se validan capas/props contra catálogo, bindings, ids de datasets y duplicados de escenas. Los presupuestos predeterminados de Asistido/Automático son 2/3 llamadas, 1/1 reparación, 8.000/25.000 tokens objetivo, 12/12 candidatos y 7.500/16.000 tokens de contexto. El recorrido descrito hace una llamada de plan y, condicionalmente, una de reparación.

**SIM, extracto del Creative Plan posterior a normalización de Guion.** Las duraciones 5/15 s propuestas por el fixture se escalan a 18/54 s para la meta 72 s. La narración exacta persiste únicamente en apertura.

```json
{
  "schemaVersion": "1.0.0",
  "title": "Prueba local",
  "narrative": "Ejemplo sintético",
  "scenes": [
    {
      "id": "apertura",
      "narrativePurpose": "Presentar el tema",
      "narration": "Un pequeño cambio puede ahorrar energía.",
      "strategy": "composition",
      "targetDurationSeconds": 18,
      "layers": [
        {"componentId": "typography.animated-title", "version": "1.0.0", "props": {"text": "Energía"}}
      ]
    },
    {
      "id": "cierre",
      "narrativePurpose": "Mostrar el resultado",
      "strategy": "composition",
      "targetDurationSeconds": 54,
      "layers": [
        {"componentId": "typography.animated-title", "version": "1.0.0", "props": {"text": "Energía"}}
      ],
      "transition": {"kind":"fade","durationInFrames":8}
    }
  ],
  "datasets": []
}
```

En la variante Datos, el plan usa `props.dataset {id,labelKey,valueKey}` y `scene.datasetIds`. El compilador incorpora título, filas seleccionadas, valores reales, fuente y unidad al clip. La prueba SIM conserva 35 y 29 kWh. Un gráfico estadístico de una salida creativa que trae cifras directas sin binding se rechaza en el planificador.

## 5. Audio, subtítulos, DSL, manifiesto y entrega

**HIST.** [Extractos y medición del MP4 almacenado](evidence/historical-media.json). El ejemplo corresponde a la prueba Studio de un borrador con cuatro escenas silenciosas y voz en la última. Identificación histórica por el texto sintético y la igualdad de SHA-256 entre la descarga y el archivo `final.mp4` almacenado.

```json
{
  "audioManifestExcerpt": {
    "schemaVersion": "1.0.0",
    "language": "es",
    "method": "asr-aligned",
    "durationUs": 2449750,
    "sampleRate": 16000,
    "channels": 1
  },
  "captionTrackCueInWave": {
    "id": "c1",
    "text": "La voz comienza en la última escena.",
    "startUs": 91000,
    "endUs": 2225000
  },
  "compiledVideoDslExcerpt": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "durationInFrames": 270,
    "audioClip": {
      "startFrame": 120,
      "durationInFrames": 74,
      "sourceStartFrame": 0,
      "sourceDurationInFrames": 74
    },
    "firstCaptionOnVideoUs": 4091000,
    "renderManifestExcerpt": {
      "schemaVersion": "1.0.0",
      "compilerVersion": "1.0.0",
      "createdAt": "1970-01-01T00:00:00Z",
      "rendererVersion": "4.0.547",
      "codec": "h264",
      "audioCodec": "aac"
    }
  }
}
```

El Audio Manifest completo referencia voz, alineación y captions por id/URI/SHA, y conserva modelo, perfil, método, mapeo de tiempos y diagnósticos. Word Alignment mide palabras y segmentos con microsegundos y confianza. Caption Track guarda cues y referencias a sus palabras. Los cues históricos conservan el mismo texto y se desplazan 4 s para corresponder al reloj del video.

El Render Manifest pertenece al DSL, incluye `registrySnapshotId`, `sourceHash` e id derivados y usa timestamp determinista. El MP4 se registra como artefacto separado tras el render. No se observó un archivo público adicional `render-manifest.json` ni un campo `artifact` insertado después en el Render Manifest. La API verifica rutas, tamaños y hashes, y Studio ofrece la descarga del MP4 final tras la validación multimedia.

Contratos canónicos: [Creative Plan](../../../contracts/schemas/creative-plan.schema.json), [Compiled Video DSL](../../../contracts/schemas/compiled-video-dsl.schema.json), [Audio Manifest](../../../contracts/schemas/audio-manifest.schema.json), [Word Alignment](../../../contracts/schemas/word-alignment.schema.json), [Caption Track](../../../contracts/schemas/caption-track.schema.json), [Render Manifest](../../../contracts/schemas/render-manifest.schema.json), [Production Job](../../../contracts/schemas/production-job.schema.json), [Job Result](../../../contracts/schemas/job-result.schema.json) y [Message Envelope](../../../contracts/schemas/message-envelope.schema.json).
