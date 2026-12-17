# Parametrización de plantillas audiovisuales

## Flujo anterior y causas

| Origen | Recorrido inspeccionado antes del cambio | Causa |
|---|---|---|
| Original 1.0.0 | El backend construía tres escenas con código en `templates.py`, utilizaba el tema, el objetivo y, para la plantilla de datos, la primera tabla y columnas detectadas. El compilador recibía las propiedades ya materializadas. | La versión tenía reglas implícitas y sus entradas disponibles apenas se representaban en el manifiesto. |
| Original 2.0.0 | Studio seleccionaba la versión del catálogo de demostración. `create_narrated_plan` cargaba el plan embebido, escalaba los tiempos y sustituía condicionalmente el guion. El compilador recibía sus gráficos originales. | El plan de demostración servía a la vez de estructura y de contenido de producción. El tema y la tabla nuevos podían quedarse en el brief. |
| Propia o editada | Studio cargaba el plan de la revisión, lo copiaba durante el alta y añadía el título y las tablas. El servidor guardaba esa copia como plan inicial de `TEMPLATE` tras la corrección de enrutamiento anterior. | Cambiar el título raíz y agregar tablas dejaba intactos los textos, las narraciones y los valores ya inscritos en las capas. |

El formulario genérico ofrecía prompts, descripciones y guiones sin segmentar aunque el motor de plantillas carecía de interpretación semántica. Tampoco exigía una tabla al seleccionar la entrada estadística ni comprobaba que los gráficos usaran sus columnas. Estos puntos corresponden a H1 y a la parte de H6 relativa a plantillas. H2 se verificó para conservar modo, origen y versión. [Auditoría inicial](README.md) · [Fase anterior](04-production-readiness.md) · [ADR de contratos y render](../../adr/002-contratos-y-render.md)

La revisión del workspace local incluyó la auditoría, sus diagramas, los ADR y el código vigente. `MASTER_SPEC.md` y la extensión cinematográfica solicitada no estaban disponibles en el workspace, por lo que la conformidad con esos dos documentos queda pendiente.

## Flujo corregido

- **Template Structure.** Una proyección retiene los identificadores de escenas y capas, su orden, componentes versionados, cámaras, transiciones y relaciones de animación. Descarta la narración, los propósitos narrativos de ejemplo y las relaciones estadísticas del plan de origen. Los tiempos conservan las proporciones al aplicar la duración objetivo.
- **Style Profile.** La tipografía, materiales y estilo base se resuelven con los componentes aprobados. Se conservan únicamente defaults audiovisuales admitidos, como iluminación, semilla, alineación y acciones de personaje. El perfil declara el estilo fijo y expone solo las variantes compatibles con la familia, el esquema y las capacidades del recurso.
- **Parameter Schema.** Asset Registry y el endpoint de revisiones de proyecto publican el perfil, las entradas admitidas, los campos obligatorios y sustituibles y el JSON Schema de cada propiedad. El navegador aplica ese esquema con AJV y el backend lo valida al construir el plan. Un parámetro desconocido, incompatible o obligatorio ausente produce un diagnóstico antes de crear trabajos.
- **Example Content y User Content.** Los planes de demostración y las revisiones originales se consultan como fuentes independientes. El plan nuevo recibe el tema, los textos literales, los segmentos y el dataset que proporciona el usuario. La selección de columnas materializa los valores, la unidad y la fuente en las capas correspondientes. La precedencia es restricciones de la plantilla, valores válidos del usuario y defaults autorizados. El tema explícito puede alimentar los títulos de capa que el usuario deja sin personalizar.

Los prompts, descripciones y guiones libres requieren cambiar a Asistido mediante una acción explícita. Studio permite abrir una demostración para inspeccionarla y guardar sus cambios de estructura como una revisión propia antes de producir. Al crear en `TEMPLATE`, Studio envía el brief y los parámetros. Production Orchestrator resuelve la revisión exacta en el servidor, verifica recursos y bindings y guarda el plan con origen `template`. En el arranque utiliza la ruta de renderizado vigente y sus comprobaciones operativas. [Diagrama Mermaid](05-template-workflow.mmd)

## Versiones y procedencia

Las tres familias originales tienen una versión parametrizable **3.0.0**. Se mantienen el catálogo, las huellas y el comportamiento histórico de **1.0.0** y **2.0.0**. Para un alta nueva se selecciona **3.0.0** o una revisión de proyecto. Las plantillas propias y editadas se resuelven por proyecto, UUID y revisión guardada. El brief y las escenas del plan fijan ese origen. La revisión de proyecto conserva las referencias del plan del que partió. Los datos se almacenan con las tablas y contratos existentes.

## Comparación reproducible

La misma tabla CSV de prueba tiene dos lecturas, Enero **35** y Febrero **29**, en **kWh**, con fuente **Medidor de campo**.

| Evidencia | 2.0.0 histórica | 3.0.0 parametrizada |
|---|---|---|
| Payload de creación | Referencia 2.0.0 y tabla normalizada | Referencia 3.0.0, misma tabla, columnas `mes` y `energia`, textos literales y segmento de escena |
| Creative Plan | Título «Ciudades en los datos», narración de ejemplo, tabla nueva ausente | «Consumo del turno», apertura «Lecturas del medidor» y tabla nueva vinculada a las dos escenas de datos |
| Clip `produccion:graph` en `compiled.json` | `[31, 49, 27, 66]`, «unidades», «Serie de demostración APVE» | `[35, 29]`, «kWh», «Medidor de campo» |
| Fotograma | Comportamiento histórico respaldado por el DSL de la comparación | «Consumo por mes», dos barras y rótulo con los dos valores, la unidad y la fuente |

La comparación contiene extractos del payload, el Creative Plan y el clip compilado en ambas versiones. El fotograma se generó a media escala en la escena del gráfico. [Comparación JSON](evidence/05-template-comparison.json) · [Fotograma](evidence/05-template-frame.png)

## Archivos y justificación

| Archivos | Cambio |
|---|---|
| `registry/application/{templates,template_parameters,seed}.py`, `registry/adapters/persistence.py` y `registry/public.py` | Familia 3.0, separación de estructura y contenido, materialización determinista y verificación de referencias publicadas. |
| `bootstrap/api.py` y `production/{application/dto,adapters/persistence}.py` | Materialización en el alta de `TEMPLATE`, antes de persistir o programar el plan, y diagnósticos para revisiones e inputs incompatibles. |
| `projects/application/{config,templates}.py`, `projects/adapters/templates_http.py` y `projects/public.py` | Exposición del perfil para revisiones guardadas y persistencia de preferencias de plantilla con versión. |
| `contracts/schemas/{common,production-brief,resource-manifest}.schema.json`, `contracts/src/index.ts`, modelos derivados Python y TypeScript y OpenAPI | Perfil y payload compartidos, con validación del mismo esquema en ambos lenguajes. |
| Studio · `workspaces.tsx`, `studio.tsx`, `render-plan.ts`, `template-fields.tsx`, `shared/api/{client,generated}.ts` | Controles según versión y capacidades, ruta explícita desde las plantillas abiertas y conservación de los flujos Manual y Asistido. |
| `test_template_parameters.py`, `test_registry.py`, `test_production_integration.py`, `contracts.test.ts` y `flows.spec.ts` | Regresiones de contenido, invariantes estructurales, alcance de revisiones, contratos, persistencia y uso de la versión 3.0 desde Studio. |
| `05-template-workflow.mmd`, `evidence/{compare-template.py,verify-diagrams.mjs,05-template-comparison.json,05-template-frame.png}` y este informe | Evidencia reproducible del workflow, los archivos de entrada y salida y el fotograma. |

## Verificación y límites

| Comprobación | Resultado |
|---|---|
| Unitarias, contractuales y compilación | 113 pruebas Python y 71 TypeScript. El caso de regresión construye dos planes con valores distintos, ejecuta el Scene Compiler real en ambos y valida cada `compiled.json` desde Python. |
| Integración | 12 pruebas aprobadas con PostgreSQL y RabbitMQ desechables. Incluyen la fijación de la revisión propia, su edición, la lectura del original histórico y la ruta determinista durante la indisponibilidad de Codex. |
| E2E | 6 flujos de navegador aprobados y 3 condicionales omitidos. El flujo de plantilla consulta el catálogo aislado, completa sus parámetros, comprueba el payload y abre el plan materializado por el orquestador. |
| Evidencia visual | Un fotograma de la escena de datos con dos barras y las cifras, unidades y fuente nuevas. Mermaid validó y renderizó el diagrama de plantillas. |

```powershell
pnpm check
pnpm --filter @apve/contracts run check
pnpm openapi:check
pwsh -NoProfile -File backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio
node backend/docs/audits/production-workflow/evidence/verify-diagrams.mjs
$scratch = Join-Path $env:TEMP ('apve-template-evidence-' + [guid]::NewGuid().ToString('N'))
python -m uv run --project backend --locked python backend/docs/audits/production-workflow/evidence/compare-template.py --workdir $scratch --summary "$scratch/comparison.json" --frame "$scratch/frame.png" --browser "C:/Program Files/Google/Chrome/Application/chrome.exe"
```

Las plantillas incluidas con gráficos declaran una tabla por instancia. Las variantes se limitan a los recursos ejecutables del catálogo. La paleta base y los materiales fijos quedan definidos por sus componentes versionados, y el flujo admite los ajustes expuestos por esos componentes. Los esquemas actuales de estas plantillas carecen de un slot para multimedia externa. Una revisión con anclas ligadas al guion anterior requiere adaptar dichas anclas antes de parametrizarse. La prueba audiovisual cubre un fotograma sintético. La síntesis de voz y el MP4 completo quedan fuera de la verificación de esta fase.
