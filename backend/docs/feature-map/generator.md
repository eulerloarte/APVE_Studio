# Mapa de funcionalidades de Generator

| Funcionalidad | Propietario y caso de uso | Entrada pública / contrato | Evidencia |
| --- | --- | --- | --- |
| Configuración de proyectos | Projects / crear y consultar | Studio / proyectos | Suite de proyectos y respuesta HTTP |
| Plantillas narradas y reutilizables | Registry publica plantillas de catálogo y Projects conserva las revisiones editadas | Studio / plantillas y `CreativePlan` con narración por escena | [Planes narrados v2](../../examples/narrated-templates), pruebas de publicación y revisiones |
| Producción manual | Production / recibir y coordinar un plan | Studio / producciones, Creative Plan | CLI de render, MP4 y FFprobe |
| Compatibilidad de recursos | Registry / resolver versión y estrategia | Búsqueda de recursos, ResourceManifest, snapshot | Fixtures de manifiestos y casos incompatibles |
| Planificación creativa | Intelligence / reservar presupuesto y solicitar plan | Creative Run, Creative Plan, comando de worker | Prueba de contrato y ejecución autorizada |
| Alineación local | Audio / medir palabras y derivar subtítulos | AudioManifest, WordAlignment, CaptionTrack | Informe del benchmark y artefactos de audio |
| Compilación y render | Rendering / compilar y generar artefacto | Video DSL, comandos de render | Fotogramas, sincronización y MP4 |
| Calidad | Quality / verificar un artefacto | Informe multimedia y resultado de trabajo | Hallazgos, pruebas de integridad y revisión |
| Cancelación y recuperación | Production / invalidar o reanudar trabajos | API de producciones, Outbox, Inbox | Pruebas concurrentes y modelo formal |

Las filas describen interfaces y puntos de verificación del producto. El [registro de fases](../architecture/progress.md) conserva la evidencia ejecutada y los pendientes del entorno.
