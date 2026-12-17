# CP-00 · Resultados y bloqueos

## Comprobaciones locales

Comandos ejecutados sobre dependencias fijadas. En el workspace existente `pnpm check` usó `UV_NO_SYNC=1`, `UV_OFFLINE=1`, `NEXT_TELEMETRY_DISABLED=1` y `TURBO_TELEMETRY_DISABLED=1`. Se repitieron las pruebas TypeScript sin caché de Turbo. Los flujos creativos usaron dobles. La comprobación local de Codex usó un home desechable vacío para comprobar rechazo de autenticación, sin turno de inferencia.

| Comando o comprobación | Resultado |
| --- | --- |
| `pnpm check` | Pasó. Ejecutó lint, arquitectura, typecheck, test y build. ESLint y Ruff sin fallos. dependency-cruiser revisó 108 módulos y 218 dependencias. Import Linter verificó 3 contratos. Typecheck Python sin errores y build de Studio, sdist y wheel completos. |
| `pnpm exec turbo run test --force` | 92 pruebas TypeScript aprobadas sin caché, 62 de contratos, 22 del worker creativo y 8 del compilador. |
| `python -m uv run --project backend --locked pytest backend -m "not integration"` | 131 aprobadas y 15 excluidas por marcador, ejecutado por `pnpm check`. |
| `pnpm --filter @apve/contracts run check` y `pnpm openapi:check` | Ambos pasaron. Verifican JSON Schema y código derivado, OpenAPI y tipos HTTP de Studio. |
| `powershell`/`pwsh` con `backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1 -Studio` | 15 pruebas de integración aprobadas con PostgreSQL 18.7 y RabbitMQ 4.2.9 desechables en `compose.test.yaml`. El runner crea credenciales efímeras, migración aislada y un proyecto Docker nuevo, y lo retira al finalizar. Incluye checkpoints, retry de composición tras cuota, delegación narrativa simulada de ChatGPT a composición con Codex simulado, reserva SQL, plan y aprobación. |
| Playwright `flows`, dentro del runner aislado | 7 aprobados y 3 omitidos por sus flags (`APVE_E2E_LIVE`, `APVE_E2E_NOTIFICATION`, `APVE_E2E_PROJECTS`). Los casos incluyen modos, preferencias, bloqueo/reintento, narrativa simulada, selector y plantilla materializada. [Pruebas](../../../../frontend/tests/flows.spec.ts) |
| `pnpm test-visual` | 1 aprobada con fixtures, Chrome local, API simulada y puerto aislado. Se verificaron escritorio, dispositivo estrecho y captura estable. [Prueba](../../../../frontend/tests/visual.spec.ts) |
| `pnpm --filter @apve/creative-worker exec tsc -p benchmark/tsconfig.json` y `pnpm lint` | Harness comprobado en TypeScript y lint final del árbol aprobado. |
| Diagramas Mermaid | Los dos diagramas AS-IS y el de dependencias de `PLANS.md` pasaron `mermaid.parse` y `mermaid.render` con SVG válido, usando la distribución local de la auditoría previa. |
| Snapshot | `snapshot.py ... --verify` comprobó el archivo y sus 282 entradas. Una segunda comprobación confirmó las mismas huellas para los paths incluidos en el workspace y el ZIP. El archivo contiene una lista explícita de fuentes y se inspeccionó por rutas sensibles y patrones comunes de credenciales. |
| Restauración | Se extrajo el ZIP en un directorio temporal nuevo. La instalación congelada de pnpm recuperó 435 paquetes de la caché original de APVE, sin descarga. `uv sync --offline --locked` instaló el entorno Python y el runner volvió a pasar 6/6 en ambas rutas. Prompts, contratos, huellas de plan/DSL, skills y cobertura coincidieron con la corrida del workspace. Solo variaron las latencias locales. |
| TLC | `pnpm verify-formal` admite `--jar` con el binario oficial fijado. El JAR no estaba en la caché local consultada. Se conserva [el informe previo](../../../verification/formal/tlc-report.txt) como evidencia histórica del modelo acotado. |

## Harness con proveedores simulados

| Caso | Llamadas monolítica / secuencial | Escenas cubiertas por ruta | Datasets y comportamiento |
| --- | ---: | ---: | --- |
| Historia tecnológica | 1 / 2 | 2 / 2 | Cronología y título. |
| Emprendimiento | 2 / 3 | 2 / 2 | Fuerza una reparación de escena por ruta. |
| Programación | 1 / 1 | 2 / 2 | La ruta secuencial usa guion definitivo y omite el proveedor narrativo. |
| Inteligencia artificial | 1 / 2 | 2 / 2 | Comparación de capacidades y personaje. |
| Visualización de datos | 1 / 2 | 2 / 2 | Conserva valores, unidad y fuente en el gráfico 2D. |
| Híbrido | 1 / 2 | 3 / 3 | Conserva valores, unidad y fuente en barras 3D. |

Los 12 recorridos validaron Creative Plan y Video DSL. Cada par tuvo la misma cobertura esperada y duración. Las reservas con `--max-calls 0` rechazaron ambos caminos antes de invocar al doble. Los conteos resultan de salidas controladas y del enrutamiento determinista, por lo que sirven para verificar la instrumentación. Las estimaciones y recibos sintéticos no acreditan uso de cuota, rendimiento de un modelo ni calidad comercial. [Reporte exportado](simulated-report.json) · [Harness](../../../workers/creative/benchmark/README.md)

## Pendientes registrados

| Pendiente | Alcance afectado |
| --- | --- |
| Obtener `MASTER_SPEC.md` y la extensión Advanced Procedural Cinematic Engine. | Contraste normativo con esos documentos. El diagnóstico del código, motor procedural y fases correctivas disponibles quedó realizado. |
| La copia actual carece de historial Git. | Revisión, divergencia y procedencia respecto de un commit permanecen indeterminadas. El ZIP cubre la referencia reproducible de fuentes de CP-00. Un commit o tag requiere autorización y una copia Git de origen. |
| Revisar el uso de cookie local de correlación en OAuth y obtener autorización real de los proveedores. | Solo la validación de acceso e inferencia con cuenta real. La integración de mensajes, contratos, estado y ejecución por dobles tiene evidencia local. |
| Fijar condiciones reales de comparación en CP-05. | Modelo y esfuerzo efectivos, catálogo persistido, entorno de render, métricas creativas, reporte de coste, duración, cuota y rúbrica humana. El snapshot y el harness quedan disponibles para la comparación aislada. |
| Flujos opcionales de Playwright y verificación formal. | Los tres E2E condicionales y TLC no se repitieron en CP-00. Se preservó su evidencia histórica cuando estaba disponible. |

CP-00 terminó tras la auditoría, el snapshot y la simulación. Inferencias reales ejecutadas y reservas reales de cuota durante CP-00, cero. Los entry points, contratos y archivos de producción permanecen iguales a los de la referencia capturada. CP-01 espera inicio explícito.
