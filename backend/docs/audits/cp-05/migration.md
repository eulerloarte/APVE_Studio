# Transición de producciones y trabajos

**Activación y retirada bloqueadas.** La matriz CP-05 compara dobles. La aceptación requiere resultados reales autorizados y una revisión cinematográfica común. La ruta `creative.plan` sigue siendo necesaria para producciones históricas.

## Evidencia de continuidad

| Situación | Evidencia local | Qué queda por resolver al migrar |
| --- | --- | --- |
| MANUAL, TEMPLATE y planes aprobados | Pruebas de modos deterministas y compilación de planes aprobados en la suite aislada. | Comparar un inventario autorizado de versiones y hashes antes y después de la transición. |
| Pendientes y en curso | Las pruebas de Production cubren leases, caducidad, fencing, duplicados y recibos obsoletos. | Inventariar trabajos `creative.plan` activos, Outbox pendiente, colas y proveedores seleccionados en el entorno autorizado. |
| Histórico AUTOMATIC | Prueba de continuidad y preservación de artefactos de un workflow histórico. | Verificar consumidores, reanudación y retención con datos y operación autorizados. |
| Secuencial con revisión | CP-04 persiste el recorrido controlado que se reanuda en T07. Asistido 1.3.0 usa voz previa y Claims Ledger en su composición ordinaria. | Validar el corte de la ruta cinematográfica, la migración de intentos pendientes y el tratamiento de bloqueos de proveedor. |

[Casos de integración](../../../tests/test_production_integration.py) · [Recuperación CP-04](../cp-04/verification.md) · [Referencia monolítica congelada](../cp-00/baseline.md)

La ejecución desechable de CP-05 verificó la materialización de plantillas sin worker creativo, el cercado de leases, el rechazo de recibos obsoletos, la reanudación exclusiva de T07 y la conservación de los artefactos de una producción AUTOMATIC histórica. Estas pruebas usaron instancias nuevas de PostgreSQL y RabbitMQ. [Regresión de rutas y plantillas](../../../tests/test_production_integration.py#L1147) · [Leases y duplicados](../../../tests/test_production_integration.py#L1027) · [Histórico AUTOMATIC](../../../tests/test_production_integration.py#L1430) · [Verificación CP-05](verification.md#verificaciones-del-repositorio)

## Secuencia de corte

1. Aprobar la matriz real, los umbrales y el plan de transición. Inventariar, de solo lectura, trabajos monolíticos pendientes y arrendados, eventos de Outbox y consumidores. Fijar un manifiesto de planes aprobados, hashes de artefactos y versiones de Registry.
2. Mantener `creative.plan` disponible para esos trabajos y conservar sus IDs, claves de idempotencia, tokens de fencing y preferencias de proveedor. Completar los intentos admitidos por la política existente. Ante bloqueo de sesión, cuota o modelo, mantener el estado de revisión. Una migración individual de un trabajo sin iniciar exige revisar sus entradas, contexto y versión. Los intentos arrendados se drenan según las transiciones vigentes.
3. Activar la ruta secuencial para producciones nuevas bajo una autorización de despliegue. Comparar inventarios y reanudar únicamente los trabajos asociados a su ruta y revisión. Validar estados de revisión, resultados duplicados, reintentos y compilación histórica. 
4. Retirar los handlers y proyecciones exclusivos cuando el inventario reconcilie productores, consumidores, Outbox y colas. Usar expand/contract para cambios de persistencia. Conservar las versiones e identificadores de los planes, recursos y medios aprobados. Actualizar la documentación canónica cuando esté disponible.

## Reversión antes de retirar el handler

Pausar el enrutamiento nuevo durante un incidente, preservar los checkpoints y volver a la configuración autorizada para producciones nuevas. Drenar los trabajos ya emitidos con su handler y versión originales. Verificar el inventario de planes, artefactos y Outbox antes de reanudar. Una reversión después de contract requiere un plan de restauración aprobado y la referencia de fuente preservada. Ninguno de estos cortes se ejecutó en CP-05.
