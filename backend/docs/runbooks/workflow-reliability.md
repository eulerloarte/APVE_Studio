# Evidencia de fiabilidad del workflow

## Producción manual por HTTP

El 28 de noviembre de 2026, una producción manual pasó de `CREATED` a `COMPLETED` en una instalación aislada con PostgreSQL 18.6, RabbitMQ 4.2.9, FastAPI en Windows, Remotion y el Quality Worker con FFprobe. Usó una escena de tres segundos del benchmark Technology Motion. El proyecto, el plan, las transiciones, la cola y los artefactos se procesaron mediante sus puntos de entrada normales.

El endpoint de descarga devolvió un MP4 de 451 886 bytes. FFprobe midió H.264, AAC, 1080 × 1920, 30 fps, 90 fotogramas y una duración de 3,008 segundos. La producción terminó en la versión 12. Su registro incluyó el DSL compilado, la vista previa, el render final y dos informes de calidad. [Video](../../examples/results/http-manual.mp4) · [Informe FFprobe](../../examples/results/http-manual.ffprobe.json)

## Entrega duplicada, cancelación y recuperación

`pnpm test-integration` ejecuta el conjunto de integración en PostgreSQL y RabbitMQ desechables. El cliente de prueba crea la producción por HTTP, solicita un lease y publica los resultados por RabbitMQ. Las comprobaciones verifican que una entrega repetida produzca una única entrada aceptada de Inbox y que un resultado tardío de una ejecución cancelada quede descartado. La prueba de interrupción adelanta la expiración de un lease creativo en la base desechable y comprueba que el flujo queda en `NEEDS_REPAIR` hasta un reintento explícito del operador.

Los servicios de pruebas se inician con `compose.test.yaml`. Las credenciales de ejecución y los roles deben corresponder a esa instalación. El consentimiento explícito de la prueba se indica mediante `APVE_ISOLATED_TEST=1`.

## Modelo formal

En Java 26 para Windows, TLC 2.19 exploró 250 866 estados generados, 47 515 estados distintos y una profundidad de 53. La búsqueda agotó la cola y completó la comprobación de los invariantes. La configuración usa dos versiones de ejecución y tres intentos por etapa. [Configuración y supuestos](../../verification/formal/README.md) · [Informe de TLC](../../verification/formal/tlc-report.txt)
