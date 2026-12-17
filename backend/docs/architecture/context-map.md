# Mapa de contextos

APVE Generator crea una **producción** dentro de un **proyecto**. El productor configura un **Production Brief**. Una intervención manual, una plantilla o el proveedor creativo entrega un **Creative Plan**. El **compilador de escenas** fija referencias de recursos y emite un **Video DSL**. El **render** convierte el DSL en artefactos audiovisuales con hashes. Producción registra el ciclo de vida de los trabajos, revisiones y artefactos.

```mermaid
flowchart LR
  Studio --> Projects
  Studio --> Production
  Studio --> Registry
  Projects -->|Proyecto autorizado| Production
  Registry -->|Versiones y snapshot| Production
  Production -->|Políticas y comandos| Broker[RabbitMQ]
  Broker --> Intelligence
  Broker --> Audio
  Broker --> Rendering
  Broker --> Quality
  Intelligence -->|Propuesta narrativa o audiovisual| Broker
  Audio -->|Audio, alineación y subtítulos| Broker
  Rendering -->|DSL, preview o video| Broker
  Quality -->|Hallazgos| Broker
  Broker -->|Resultados tipados| Production
  Production -->|Eventos y proyecciones| Analytics
```

| Módulo | Propiedad y publicación |
| --- | --- |
| Projects | Proyectos y configuración de Generator. Expone identificadores y configuración validada. |
| Production | Agregado Production, transición de estados, selección de workflow Generator, trabajos, leases, Outbox e Inbox. |
| Registry | Manifiestos aprobados, versiones, dependencias, licencias, snapshots, solicitudes de recursos y conocimiento creativo con alcance de proyecto. |
| Intelligence | Presupuesto y registro de usos por operación. Creative Worker resuelve el proveedor por capacidad. Codex SDK puede proponer narrativa y composición. ChatGPT requiere autorización de inferencia independiente. |
| Audio | Preparación de narración, medición temporal del habla, alineación, subtítulos y mezcla. |
| Rendering | Compilación audiovisual y render determinista con recursos aprobados. |
| Quality | Verificación multimedia y hallazgos, con aprobación condicionada por las políticas de Production. |
| Analytics | Proyecciones de estado, latencia, coste, reutilización y rendimiento. |

Production es dueño de la transición global. Los workers aceptan trabajos tipados y entregan resultados referenciados. Los módulos Python exponen operaciones públicas y los adaptadores se componen en la entrada de la aplicación. El dominio y los casos de uso aplican la dirección de dependencias definida en los guardarraíles del repositorio. El compilador convierte tiempo del audio a fotogramas y resuelve sus anclas. Studio publica ediciones al backend y consume estados y artefactos.

En Asistido, Production valida y guarda la revisión narrativa antes de solicitar composición. Registry recibe sus requisitos para acotar candidatos. El resultado audiovisual agrega recursos y encuadres a esa revisión. El contexto de producción y la versión objetivo identifican la narrativa que debe recuperarse en los reintentos. [Informe de integración](../audits/production-workflow/07-creative-providers.md)

En el recorrido controlado, un operador puede extraer candidatos de una ejecución final validada. Production acredita la revisión y Registry administra versiones y aprobación. El trabajo creativo recibe fragmentos compatibles de su propio proyecto, sujetos al lease y al presupuesto existente. [Conocimiento creativo](../audits/cp-06/README.md)

Las capacidades audiovisuales consumen contratos neutrales respecto del origen de una producción. Una futura revisión de Factory Video debe evaluar sus contratos y el aislamiento requerido antes de definir su integración.
