# RabbitMQ y recuperación

El proyecto `apve` administra un broker RabbitMQ de nodo único. Los puertos AMQP y de administración se publican en loopback. Las credenciales iniciales son propias de APVE. El broker almacena datos en un volumen propio y sus health checks verifican el nodo y el listener.

```powershell
docker compose up --wait -d rabbitmq
docker compose exec rabbitmq rabbitmq-diagnostics -q check_running
docker compose exec rabbitmq rabbitmqctl list_exchanges -p apve name type durable
docker compose exec rabbitmq rabbitmqctl list_queues -p apve name messages_ready messages_unacknowledged consumers
```

El vhost `apve` declara cuatro exchanges topic durables, `apve.commands`, `apve.events`, `apve.retry` y `apve.dead-letter`. Los consumers activos declaran sus colas y bindings. Los routing keys incorporan la versión del contrato. Los mensajes referencian artefactos mediante identificadores, ubicaciones autorizadas y hashes.

## Publicaciones sin confirmar

Comprueba estado del broker y presencia de los consumidores. Outbox conserva la publicación hasta que el broker confirme su recepción. Un resultado duplicado debe conservar la misma clave lógica y quedar deduplicado por Inbox.

## Trabajo interrumpido o cancelado

Consulta el identificador de producción, el trabajo, el lease vigente y la versión de ejecución. El orquestador debe resolver expiración, cancelación o recuperación y aceptar resultados según la versión activa. Guarda el identificador de correlación y los últimos códigos de error al diagnosticar.

## Trabajos en dead letter

Consulta la clave de enrutamiento, el intento y el código de error. Resuelve el fallo original antes de autorizar un nuevo trabajo. Si el servicio creativo pudo haber consumido una consulta y su resultado es desconocido, sigue la recuperación específica de la ejecución creativa antes de repetirla.
