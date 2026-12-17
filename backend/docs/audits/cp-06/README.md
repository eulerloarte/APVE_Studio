# CP-06 · Conocimiento creativo versionado

La fase implementa extracción y reutilización deterministas en el recorrido controlado de APVE. CP-04 aportó un ensamblaje trazable y un render final controlado. CP-05 verificó las salidas de ambos recorridos con dobles y conserva pendientes el benchmark real, la nota cinematográfica completa y la activación ordinaria del secuencial. Las aprobaciones del ejemplo pertenecen a un entorno desechable y tienen alcance de proyecto. [Evidencia CP-04](../cp-04/verification.md) · [Resultados CP-05](../cp-05/verification.md)

## Arquitectura

```mermaid
flowchart LR
  Q[Quality Gate final pasado] --> P[Production completa la ejecución]
  P --> X[Operador solicita extracción]
  A[T01 T06 T07 T08 estructurados] --> X
  X --> C[Registry registra candidatos]
  C --> H[Operador revisa procedencia y licencia]
  H --> R[Registry publica la versión aprobada]
  R --> F[Filtro de proyecto y dependencias vigentes]
  F --> W[Leasing de trabajo controlado]
  W --> B[Context Builder recibe fragmentos]
  W --> L[Router valida composición local]
  B --> T[Recibo de selección y procedencia]
  L --> T
  T --> D[Creative Brain proyecta la evidencia]
```

Production comprueba el estado `COMPLETED`, el proyecto, las revisiones T07 y T08 y sus huellas. El informe final debe corresponder al video y a la duración del DSL de la misma ejecución. Se verifican los bytes de los archivos final y Quality. El comando de extracción usa los artefactos estructurados. `CREATIVE_BRAIN.md` sigue siendo una proyección documental y registra los usos aceptados a través del recibo creativo.

Registry conserva las versiones y revisiones en `registry.knowledge_versions` y `registry.knowledge_reviews` del PostgreSQL ya existente. El hash cubre fragmento, licencia y dependencias con sus huellas. El mismo contenido se registra una sola vez para cada posición de origen. Una variación genera una versión nueva en `CANDIDATE`. La revisión y el registro de la transición comparten transacción. [Contrato de conocimiento](../../../contracts/schemas/creative-knowledge.schema.json) · [Migración 0011](../../../migrations/versions/0011_creative_knowledge.py)

## Extracción y selección

| Etapa | Patrones extraíbles y uso |
| --- | --- |
| T01 | Secuencia de propósitos narrativos, apertura y cronología. La selección admite coincidencias con cualquiera de los nichos declarados. |
| T04 | Tema de estilo reconocido y reconstrucción histórica. El contexto se acota a la escena y StoryBeat cuando la narrativa los identifica. |
| T05 | Receta de título frontal con un solo slot. Usa el título del brief nuevo, pose fija y recursos de la versión aprobada. Omite el turno local T06 únicamente si el Router confirma la asignación y el plan supera sus validaciones. |
| T06 | Estructura de shot, presets de cámara, interacción y visualización técnica. Los lotes reciben solo fragmentos compatibles con la escena, sus capacidades y el catálogo fijado. |
| T07 | Transiciones y tipos de ancla. Se registran referencias compatibles con la composición sincronizada. Los tiempos se resuelven con los artefactos y el reloj vigentes de la producción. |

Se extraen enumeraciones, conteos y parámetros controlados. El contenido factual, nombres de personajes, código, textos de títulos, filas de datos, guiones y justificaciones en lenguaje natural se quedan en la producción original. Context Builder sitúa los fragmentos debajo de `untrustedData` y omite su inclusión si agotan el presupuesto de contexto. La salida y la autoridad de cada turno se conservan bajo su contrato normal. La ruta controlada persiste versión, procedencia, escena y motivo de cada uso. [Extracción](../../../src/apve/modules/registry/domain/knowledge.py) · [Selección en el worker](../../../workers/creative/src/creative-knowledge.ts)

```mermaid
stateDiagram-v2
  [*] --> CANDIDATE: extracción
  CANDIDATE --> VALIDATED: comprobación de licencia y dependencias
  CANDIDATE --> REJECTED: decisión humana
  VALIDATED --> APPROVED: decisión humana
  VALIDATED --> REJECTED: decisión humana
  APPROVED --> DEPRECATED: decisión o nueva versión aprobada
  APPROVED --> REVOKED: decisión humana
  DEPRECATED --> REVOKED: decisión humana
```

La aprobación queda disponible para el operador local autenticado en el host y con acceso a la base de APVE. Se registra actor, fecha, motivo y versión mediante el comando de revisión. El servicio de trabajos creativos expone lectura bajo el lease de la producción. Una versión deja de ser elegible al revocarse, deprecarse o perder una licencia o dependencia compatible. El flujo referencia versiones existentes de componentes y mantiene intactas las reglas de publicación de recursos. [Operación de revisión](../../../src/apve/bootstrap/knowledge.py) · [Persistencia y filtros de Registry](../../../src/apve/modules/registry/adapters/knowledge.py)

## Operación local

Con la base y el almacenamiento de un entorno autorizado ya configurados, usa los identificadores del proyecto, producción y patrón que devuelve APVE. En la aprobación, el motivo registra la revisión creativa y los derechos que autorizan la reutilización en ese proyecto.

```powershell
python -m uv run --project backend --locked python -m apve.bootstrap.knowledge --project $projectId extract --production $productionId --license $licenseRef
python -m uv run --project backend --locked python -m apve.bootstrap.knowledge --project $projectId review --pattern $patternId --version 1 --status VALIDATED --reason $validationReason
python -m uv run --project backend --locked python -m apve.bootstrap.knowledge --project $projectId review --pattern $patternId --version 1 --status APPROVED --reason $approvalReason
```

## Alcance de activación

Las sugerencias se habilitan en `controlled_creative_pipeline` para unidades simuladas. La extracción de producciones reales requiere una ruta secuencial ordinaria validada y evidencia autorizada. La resolución local implementada cubre la receta de título indicada. Las demás categorías se entregan como señal estructurada o referencia de verificación temporal. El proyecto es la frontera inicial de reutilización. CP-07 queda fuera de esta fase.

Las búsquedas resuelven las equivalencias históricas antes de comparar nichos y preservan las huellas de los patrones guardados. La extracción nueva usa los cuatro valores vigentes. Los patrones cuya única etiqueta histórica era `hibrido` quedan fuera de la selección por nicho. [Equivalencias](../cp-01/README.md#tipologías-de-nicho)

[Pruebas y reproducción del ejemplo](verification.md)
