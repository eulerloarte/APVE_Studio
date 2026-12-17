# ADR 003 — PostgreSQL compartido y entrega recuperable

Estado aceptado.

La instancia central de PostgreSQL aloja la base `apve` con roles separados para administración, migración y ejecución. Compose controla RabbitMQ. La instancia y el volumen PostgreSQL del operador conservan su ciclo de vida externo. Las pruebas usan servicios desechables y las operaciones sobre APVE se verifican contra el identificador del servidor y la base seleccionada.

RabbitMQ entrega mensajes al menos una vez. Outbox vincula la transición y su trabajo a una publicación durable. Inbox deduplica resultados dentro de la transacción de Production. Los trabajos largos requieren leases con fencing y renovación. La cancelación invalida resultados obsoletos. La pérdida de respuesta del proveedor creativo exige una política de recuperación explícita para evitar repetir consumo opaco.

Los mensajes y la base almacenan referencias, hashes y metadatos de los artefactos. El almacenamiento multimedia local puede distribuirse mediante un volumen compartido o adaptador remoto cuando cambie la topología de despliegue.
