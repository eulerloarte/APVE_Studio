# CP-05 · Benchmark controlado

La evaluación usa la referencia monolítica preservada en CP-00 y el recorrido secuencial T00–T08 con dobles. [Protocolo congelado](experiment.json) · [Corpus BC01–BC06](../../../workers/creative/benchmark/cases.json) · [Manifiesto de CP-00](../cp-00/baseline.md) · [Evidencia de CP-04](../cp-04/verification.md)

## Diseño experimental

| Fase | Condiciones |
| --- | --- |
| B01 | Reproducción histórica de CP-00 desde el ZIP verificado de 282 archivos. Se conservó el tope histórico de tres turnos. Se ejecutó el harness histórico de ambas rutas para contrastar el informe publicado. |
| B02 | Piloto BC03 y BC06, una ejecución por arquitectura. Las cuatro ejecuciones cuentan como la primera repetición de esos casos en la matriz de 36. Se fijó un techo común de seis llamadas simuladas por producción, con hasta una reparación y concurrencia de uno. B01 queda fuera de esta matriz por su techo distinto. |
| B03 | Las mismas seis entradas y tres repeticiones secuenciales con selección del envelope de menor tamaño. B02 monolítico sigue como referencia, y B02 secuencial sirve para medir el ajuste. Se cotejan hashes de plan, DSL y ensamblaje entre las variantes secuenciales. |

Las dos rutas usan los mismos briefs, tablas sintéticas, guion literal de BC03, restricciones, duración de 24 s a 30 FPS, resolución 1080 × 1920, semilla 14, voces deshabilitadas y versiones del catálogo. BC02 induce un candidato inválido en la primera propuesta para observar una reparación. BC06 solicita dos shots con la misma identidad de personaje en T06. En la ruta monolítica se compara la cobertura de la escena y su recurso, sin atribuirle metadatos de shots que su contrato no registra.

El protocolo y la evidencia archivados conservan los identificadores originales de casos. Al ejecutar los fixtures secuenciales con la versión actual, el adaptador traduce esos identificadores al [vocabulario visual de CP-01](../cp-01/README.md#tipologías-de-nicho). BC06 combina explícitamente `comparativa-negocios` y `analisis-y-guia`. Una repetición con los prompts actuales requiere registrar sus propias huellas y métricas.

La identidad experimental de proveedor es `CODEX_SDK` con el mismo doble de recibos para ambos recorridos. El modelo y el esfuerzo de razonamiento reales carecen de una observación. Los recibos sintéticos normales usan 120 tokens de entrada y 45 de salida. Las reparaciones carecen de recibo y dejan nulo el total sintético correspondiente. El presupuesto reserva tokens estimados de contexto. Las latencias locales incluyen materialización y validadores de cada recorrido. La inicialización del proceso Python por lote se registra aparte. El corte en el informe se indica por tarea. Las métricas de cuota efectiva, consumo reportado, razonamiento real, caché remota y costo permanecen desconocidas.

No se encontró un manifiesto de autorización suministrado por el usuario, `MASTER_SPEC.md` ni referencias audiovisuales autorizadas de Yahoo o NVIDIA en esta copia. La ruta real del harness falla antes de abrir un proveedor. La validación del manifiesto en memoria verifica identificador, proveedor, fecha y presupuestos. El consumo real requiere también límites verificables de entrada y salida, incluidos tokens de razonamiento, y recibos conciliables. La interfaz instalada de Codex SDK 0.172.0 carece de ese control por turno. El presupuesto real sigue en cero. [Revisión de proveedores y datos de autorización](live-benchmark.md)

## Umbrales y continuidad

Los parámetros iniciales quedaron fijados antes del piloto. Siguen sujetos a aprobación del usuario. Los indicadores técnicos de las simulaciones se registran con su ámbito y dejan la aceptación real bloqueada. La rúbrica cinematográfica dispone de una muestra ciega y métricas técnicas de los renders del piloto. Las notas de naturalidad, ritmo, calidad editorial y calidad ponderada requieren revisión específica. [Rúbrica](rubrica.md) · [Resultados y verificación](verification.md) · [Transición y reversión](migration.md)

La activación ordinaria del recorrido cinematográfico, la retirada de la ruta monolítica y el experimento híbrido continúan sujetos a evidencia y autorización. CP-06 queda fuera de esta fase.
