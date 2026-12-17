# APVE Generator

- APVE produce videos programáticos a partir de briefs, planes creativos y datos. El motor de compilación y render funciona sin proveedor creativo.
- Un proyecto agrupa producciones. La planificación entrega un Creative Plan, el compilador entrega Video DSL, el registro fija versiones de recursos y la producción conserva sus trabajos y artefactos.
- Python administra dominio, persistencia, mensajería, audio y calidad. TypeScript administra composición, compilación audiovisual, render, Studio y el adaptador de Codex.
- Cada módulo Python publica su interfaz en `public.py`. Dominio y aplicación conservan la dirección de dependencias descrita en el Context Map. En Studio, la dirección es `app → widgets → features → entities → shared`.
- `backend/contracts/schemas` contiene la fuente JSON Schema. Regenera o verifica el código derivado mediante `pnpm --filter @apve/contracts run check`.
- Usa la [taxonomía visual de CP-01](backend/docs/audits/cp-01/README.md#tipologías-de-nicho) para entradas nuevas. Conserva los alias históricos al leer artefactos y aplica las equivalencias al seleccionar contexto. Reutiliza los mismos directorios de skills para todos los nichos.
- Ejecuta `pnpm bootstrap` para instalar y `pnpm check` para verificar. PostgreSQL central se usa únicamente para APVE. Las pruebas de infraestructura usan `compose.test.yaml` y credenciales desechables.
- Para cambios a guardarraíles, aislamiento o reglas de publicación requiere revisión explícita. Conserva evidencia reproducible y registra verificaciones pendientes en la documentación de la fase.
