# Evidencia de Generator

## Render manual

Se ejecutó en Windows, en un Intel Core i7-10750H de 6 núcleos y 12 hilos con 31,9 GiB de RAM. El host expone Intel UHD y una GeForce GTX 1650. El renderer usó Chromium Headless Shell 158.0.8127.2 con ANGLE y concurrencia 4. La ejecución confirmó WebGL mediante fotogramas 3D. El uso efectivo de una GPU física durante esos renders queda sin medición. Node.js 24.12.0, Remotion 4.0.547 y FFprobe 8.1.1.

Los tres MP4 contienen video H.264 de 1080 × 1920 a 30 FPS y una pista AAC. Las producciones son manuales y el audio de sus ejemplos se configuró sin narración. El tiempo de pared comprende la invocación del comando, composición y render. Para C incluyó una comprobación de dependencias que PNPM ejecutó automáticamente. Los tiempos son mediciones locales de una ejecución, sin ajuste por actividad concurrente.

| Producción | Duración | Fotogramas | Bytes | Tiempo de pared | Evidencia |
| --- | ---: | ---: | ---: | ---: | --- |
| Del comando al fotograma | 80 s | 2.400 | 9.017.273 | 117,0 s | [MP4](../../examples/results/technology-motion.mp4) · [FFprobe](../../examples/results/technology-motion.ffprobe.json) · [Fotogramas](../../examples/results/technology-contact-sheet.png) |
| La oficina que recuperó su mañana | 70 s | 2.100 | 8.467.952 | 99,5 s | [MP4](../../examples/results/business-automation.mp4) · [FFprobe](../../examples/results/business-automation.ffprobe.json) · [Fotogramas](../../examples/results/business-contact-sheet.png) |
| Ciudades en los datos | 90 s | 2.700 | 18.790.472 | 149,4 s | [MP4](../../examples/results/3d-data-storytelling.mp4) · [FFprobe](../../examples/results/3d-data-storytelling.ffprobe.json) · [Fotogramas](../../examples/results/3d-data-contact-sheet.png) |

- Duración en segundos: fotogramas totales divididos entre FPS, contrastada con el contenedor.
- Tiempo de render: segundos de pared del comando. El cociente tiempo de render/duración se calcula por producción bajo el mismo perfil.
- Reutilización: instancias que apuntan a un componente aprobado antes de la producción divididas entre el total de instancias visuales. Los ejemplos manuales referencian la biblioteca incorporada. Falta extender la medición a una muestra de producciones reales.
- Consumo de tokens: suma de entrada y salida reportadas por el proveedor para una producción. La caché de entrada se registra como métrica adicional. El modo manual ejecutado prescinde de llamadas creativas. La sesión autenticada y las mediciones de los modos asistido y automático siguen pendientes.
- Integridad estadística: recuento de cifras que difieren del conjunto autorizado o que pierden su unidad y procedencia. Los ejemplos usan series sintéticas declaradas. Las pruebas del compilador cubren referencias y unidades incompatibles.

## Integración

El archivo [HTTP manual](../../examples/results/http-manual.mp4) pasó por FastAPI, PostgreSQL y RabbitMQ aislados, Render Worker y Quality Worker. El [informe de fiabilidad](../runbooks/workflow-reliability.md) registra cancelación, deduplicación, leases y recuperación.

El [benchmark local de API](../../examples/results/api-load.json) ejecutó 120 lecturas con concurrencia de ocho, 30 por ruta, mientras el host procesaba otras pruebas. Registró 120 respuestas válidas, mediana global 587,99 ms y p95 1.009,67 ms. Es una prueba de carga acotada sobre cuatro rutas de lectura, con PostgreSQL aislado. No mide throughput del flujo audiovisual. Se reproduce con `python backend/scripts/benchmark_api.py http://127.0.0.1:8000 --requests 120 --concurrency 8`.

El [video narrado](../../examples/results/narrated-word-anchor.mp4) produce el KPI al pronunciar «30%». [Fotogramas de verificación](../../examples/results/narrated-word-anchor.frames.png) · [Informe de calidad](../../examples/results/narrated-word-anchor.quality.json) · [Benchmark de audio](audio.md)

## Studio

[Captura de escritorio](../../examples/results/studio-desktop.png) · [Captura móvil](../../examples/results/studio-mobile.png). Las pruebas de Playwright comprueban la edición, apertura de plantillas y disposición de ambos tamaños. El caso con `APVE_E2E_LIVE=1` usa PostgreSQL y RabbitMQ aislados, API local y workers reales.

Chromium descargó un video de 150 fotogramas mediante el botón de Studio. FFprobe registró 1080 × 1920, 30 FPS, 5,013 segundos de contenedor y pistas H.264/AAC. El SHA-256 coincide con el artefacto final publicado. [Video descargado](../../examples/results/studio-download.mp4) · [FFprobe](../../examples/results/studio-download.ffprobe.json) · [Evidencia](../../examples/results/studio-download-evidence.json)
