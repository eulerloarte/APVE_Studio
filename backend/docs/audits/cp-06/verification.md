# Verificación de CP-06

La demostración usa tres producciones controladas de un mismo proyecto. La primera presenta una sincronización defectuosa. La recuperación repite T07, compila y completa el Quality Gate. La extracción parte del ensamblaje de esa producción. Las otras dos usan el mismo brief entre sí y pasan por la misma composición controlada. La primera prueba la receta aprobada y la segunda el recorrido tras revocarla.

El caso comprueba el bloqueo de una fuente defectuosa, idempotencia de la extracción, transiciones de estado, derechos y alcance del proyecto. Tras la aprobación, compara la asignación de la receta y el recibo con el recorrido original. También depreca temporalmente un componente en la base desechable para comprobar que Registry excluye sus patrones dependientes. [Caso de integración](../../../tests/test_production_integration.py) · [Pruebas de contexto](../../../workers/creative/test/context.test.ts)

## Resultado del ejemplo

El Quality Gate final pasó con 60 fotogramas. La extracción registró cuatro candidatos de narrativa, estilo, shot y receta de escena. Registry registró las transiciones `VALIDATED`, `APPROVED` y `REVOKED` de la receta con su mismo ID, versión, actor de prueba, fecha y motivo. La producción de origen y las dos destinatarias pertenecen al mismo proyecto de la prueba. [Recibo de Quality del origen](evidence/quality-final.json) · [Registro y uso de la receta](evidence/reuse.json)

| Condición del destino | Resultado de composición | Llamadas simuladas |
| --- | --- | ---: |
| Receta aprobada y dependencia disponible | Estrategia A. El título «Una producción diferente» se materializó con los parámetros del brief de destino. | 1 |
| Receta revocada, mismo brief | Estrategia B. La escena volvió a resolverse en la llamada local de composición. | 2 |

Se bloquearon `CANDIDATE`, `VALIDATED`, `REJECTED` y `DEPRECATED`, la receta revocada, la dependencia deprecada y las consultas de otra tipología o proyecto. El ensayo híbrido seleccionó la sugerencia técnica y la histórica en escenas distintas y comprobó la omisión del fragmento al alcanzar el presupuesto del envelope. Estos son conteos de llamadas de un fixture. El caso usa el video de CP-04, cuyo SHA-256 coincidió con el render local repetido para CP-06. El informe final exportado tiene la misma huella que el artefacto citado por el patrón. [Video final de referencia](../cp-04/evidence/final.mp4) · [Quality de vista previa](evidence/quality-preview.json)

## Reproducción

Desde la raíz de APVE, el runner arranca PostgreSQL y RabbitMQ desechables, aplica las migraciones y desmonta los servicios al terminar. Con `APVE_CP06_EVIDENCE`, la prueba renderiza el video final y su vista previa mediante el renderer existente y guarda el informe. El caso estándar usa los medios controlados equivalentes archivados en CP-04 y vuelve a ejecutar Quality sobre ellos. `APVE_CP06_RENDER=0` permite este mismo recorrido con exportación de evidencia.

```powershell
$env:APVE_CP06_EVIDENCE = Join-Path (Get-Location) ('var/evidence/cp-06/cp06-evidence-' + [guid]::NewGuid())
$env:PYTEST_ADDOPTS = '-k "cp06_extracts or controlled_cinematic_plan_recovers" --tb=short'
& backend/docs/audits/production-workflow/evidence/run-readiness-integration.ps1
```

Para ejecutar la suite general y comprobar los contratos derivados en el workspace:

```powershell
pnpm check
pnpm --filter @apve/contracts run check
pnpm openapi:check
```

## Verificaciones del repositorio

- `pnpm check` pasó lint, arquitectura, tipos, pruebas y compilación de backend y Studio. Pasaron 169 pruebas Python, 84 de contratos, 42 del worker creativo y 8 del compilador de escenas.
- Pasaron la comprobación de contratos derivados, OpenAPI y el chequeo de tipos del harness creativo.
- La suite desechable verificó 17 casos de regresión, incluidos MANUAL, TEMPLATE y la recuperación cinematográfica de CP-04. Omitió la prueba opcional de navegador de Studio. El nuevo caso pasó en la repetición aislada tras cerrar el consumidor de origen antes de iniciar los nuevos recorridos. El runner retiró los contenedores y la red de ambas ejecuciones.
- Las exportaciones locales están en `var/evidence/cp-06/` y los registros de las comprobaciones en `var/logs/cp-06/`.
