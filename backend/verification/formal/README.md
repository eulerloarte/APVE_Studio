# Verificación del workflow APVE

`APVEWorkflow.tla` modela una producción desde la compilación hasta la validación y publicación. Representa dos versiones de ejecución y hasta tres intentos en cada etapa. El workflow puede recibir un resultado de un lease vencido, repetir una entrega después de haberla procesado y cancelar mientras existen órdenes o resultados en el broker.

TLC comprueba estas propiedades para todos los estados del modelo acotado.

- El render y la validación requieren el DSL de la versión de ejecución vigente.
- Cada lease vigente identifica la etapa y el intento en curso, y los reintentos permanecen acotados.
- La publicación exige un artefacto de la versión vigente y un resultado de calidad aceptado.
- Una ejecución cancelada queda excluida de la publicación.
- Cada etapa cambia el estado de una versión como máximo una vez y cada transición aceptada corresponde a una entrada de Inbox.
- Las órdenes confirmadas, los leases y los resultados preservan su relación causal.

La entrega se representa con un conjunto de órdenes o resultados que permanece disponible para redelivery. El Outbox se abstrae a la orden de la etapa activa y las entregas anteriores permanecen en la cola. La tentativa representa el token de fencing. La confirmación a RabbitMQ es un paso independiente del envío, y las transacciones del agregado se modelan de forma atómica. La aprobación de calidad y el DSL compilado se tratan como entradas válidas del flujo. Las mediciones de tiempo y las propiedades de AMQP, SQL y vivacidad se verifican fuera del modelo. La configuración permite stuttering en los estados terminales y desactiva la comprobación de deadlock.

Ejecuta `pnpm verify-formal`. El comando requiere Java, descarga el JAR de la versión oficial TLA+ 1.7.4 y comprueba su SHA-256 antes de ejecutarlo. Se puede proporcionar una copia local con `python backend/verification/formal/verify.py --jar /ruta/tla2tools.jar --report resultado.txt`. Consulta [la versión oficial de TLA+ Tools](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4).
