# ADR 001 — Monolito modular y workers por capacidad

Estado aceptado.

El núcleo de negocio de APVE vive en un monolito Python modular. Cada módulo complejo separa el dominio, los casos de uso y los adaptadores. Los workers Python o TypeScript ejecutan operaciones técnicas y devuelven resultados mediante RabbitMQ. Production centraliza el estado global y programa las etapas mediante un workflow Generator tipado y versionado.

El monorepo separa el backend de Studio. Los paquetes audiovisuales TypeScript pertenecen al backend y publican sus puntos de entrada. Studio sigue una organización por funcionalidades y puede utilizar los contratos compartidos y el reproductor audiovisual público. Las reglas de negocio se verifican en el módulo Python propietario.

Los límites se verifican con Import Linter, dependency-cruiser y controles de CI. El [mapa de contextos](../architecture/context-map.md) identifica los propietarios de cada decisión.
