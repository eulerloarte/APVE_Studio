# Contratos compartidos

Los documentos de `schemas/` son la fuente canónica y usan JSON Schema Draft 2020-12. Sus identificadores HTTPS sirven para resolver referencias localmente. Ningún validador consulta la red. OpenAPI describe por separado la superficie HTTP.

- Ejecuta `pnpm --filter @apve/contracts generate` al modificar `schemas/` y conserva los archivos generados en el mismo cambio.
- Usa `parseContract(nombre, datos)` o `assertContract(nombre, datos)` en TypeScript para validar un documento completo con Ajv. Usa `contractZod(nombre)` cuando un formulario necesite mensajes asociados a campos.
- Importa los modelos y `validate_contract(nombre, datos)` desde `apve.shared_kernel.contracts` en Python. Los atributos Python usan `snake_case`. `wire()` conserva los nombres JSON, omite propiedades opcionales ausentes y conserva los `null` explícitos previstos por el esquema.
- `fixtures/valid.json` y `fixtures/invalid.json` se ejecutan en ambos lenguajes. Añade casos para restricciones nuevas y conserva ejemplos válidos de versiones vigentes.

Los contratos de dominio de esta versión usan `schemaVersion: "1.0.0"`. El sobre de RabbitMQ usa `schema_version: "1.0.0"`. `message_type` selecciona el contrato de su `payload`. Los tipos de mensaje, versiones desconocidas y campos adicionales se rechazan al deserializar. El despliegue conserva esquemas y adaptadores explícitos durante una migración y publica el nuevo enrutamiento con su versión. Una ampliación solo se considera compatible después de probar lectores, productores y los artefactos persistidos de las versiones afectadas.

Los tiempos de audio están en microsegundos enteros. Los clips usan frames enteros y se interpretan como intervalos semiabiertos `[startFrame, startFrame + durationInFrames)`. El compilador valida relaciones entre documentos, rangos, superposiciones y consistencia del snapshot. El registro ejecutable valida las propiedades JSON de cada componente contra su esquema específico.

`Typology` enumera los cuatro nichos de entrada y las propuestas creativas nuevas. `StoredTypology` permite también los siete alias históricos en briefs, planes y conocimiento versionado. La API de alta usa `NewNarrativeProfile`, que aplica `Typology` y conserva las propiedades estrictas del perfil. [Equivalencias de lectura](../docs/audits/cp-01/README.md#tipologías-de-nicho)
