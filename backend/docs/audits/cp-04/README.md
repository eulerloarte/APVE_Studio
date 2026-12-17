# CP-04 · Ensamblaje determinista y Creative Brain

T08 toma las revisiones fijadas por Production y ensambla un `CreativePlan` ejecutable. Conserva el plan narrativo de T01, añade el plan cinematográfico de CP-03 y verifica la prueba de sincronización de T07. El plan cinematográfico queda integrado en el contrato público como un campo opcional. Scene Compiler consume ese campo y el renderer conserva su entrada de Video DSL.

## Fuentes y resultados

| Etapa | Entrada de T08 |
| --- | --- |
| T00–T03 | Brief normalizado, Narrative Plan, Claims Ledger, Speech Script, presupuesto, reloj y, cuando corresponde, manifiesto de voz, Word Timeline y Caption Plan. |
| T04–T05 | Dirección y requisitos en el resultado de CP-03, vínculos a los StoryBeats y exactitud de las asignaciones frente al catálogo aprobado que Production congeló al preparar el trabajo. |
| T06 | Plan cinematográfico declarativo, separado del DSL en el checkpoint durable. Contiene dirección, asignaciones, recetas, shots y acciones. |
| T07 | DSL sincronizado del compilador. Se comprueban recursos, formato, capas, límites, continuidad de intervalos, referencias a acciones y política de subtítulos. Cuando el audio medido tiene una cola sin alinear, el último shot conserva cobertura visual hasta el final de la pista. |
| T08 | `CreativePlan` con narrativa preservada, manifiesto de referencias, cobertura, validación y hash del contenido lógico. |

Los artefactos se identifican por producción, versión objetivo, Work Unit ID y revisión. Una revisión anterior de una etapa sigue siendo compatible en una ejecución posterior si los consumidores apuntan a esa referencia y su hash coincide. Las fechas del manifiesto de render quedan fuera de la huella lógica. El manifiesto de T08 conserva los hashes exactos de las entradas persistidas.

[Flujo y garantías](assembly-flow.mmd) · [Recuperación](checkpoint-recovery.mmd) · [Verificación reproducible](verification.md) · [Contratos](../../../contracts/schemas/creative-assembly.schema.json)

## Creative Brain

La migración `0010_creative_brains` guarda revisiones de Markdown como proyecciones de Production. El exportador genera los quince apartados consultando los checkpoints y registra las referencias del render y sus Quality Gates. El historial conserva el hash del Markdown previo. El documento representa cada justificación registrada y muestra «No disponible» en su ausencia. Su contenido se puede regenerar a partir de los artefactos estructurados. El compilador consume contratos estructurados.

Los metadatos de reutilización registran IDs, versiones, hashes, tipologías, capacidades, procedencia, evidencia y la obligación de revalidar las licencias en Registry. La extracción y el registro de patrones corresponden a CP-06. Las revisiones históricas conservan los valores de tipología grabados en su plan y sus huellas. [Compatibilidad de CP-01](../cp-01/README.md#tipologías-de-nicho)

## Reparación y control

Cada diagnóstico incluye código, severidad, referencia de artefacto, campo, etapa propietaria, Work Unit ID, revisión, etapas afectadas y acción permitida. Si la única incompatibilidad pertenece a T07, el reintento usa una unidad local con presupuesto de proveedor cero. Reutiliza el T06 persistido, recompila con el registro congelado y vuelve a validar T08. El reintento determinista se limita a una vez y conserva el fencing, la deduplicación y los reintentos técnicos existentes.

Los problemas de T00–T06 quedan bloqueados para corregir la unidad propietaria. Las reparaciones simuladas dentro de CP-03 conservan su presupuesto. La programación durable automática de correcciones entre etapas creativas fuera de T07 queda pendiente. En ejecución controlada sigue vigente la aprobación humana y el modo sin audio. La variante narrada de esta fase se ejecutó localmente con el reloj medido de CP-02 y el mismo T08. La conexión ordinaria de audio previo a la composición se documenta en [CP-02](../cp-02/README.md#orden-operativo). La activación ordinaria del ensamblaje cinematográfico de CP-04 sigue pendiente.

Se conservan las rutas Manual y Plantilla de parametrización determinista y `creative.plan` como ruta histórica independiente. La suite verifica que los bloqueos de sesión o cuota no seleccionan otro proveedor. `MASTER_SPEC.md` y la extensión cinematográfica externa siguen ausentes de esta copia.
