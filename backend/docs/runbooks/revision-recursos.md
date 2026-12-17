# Revisión y publicación de recursos

`POST /api/v1/registry/asset-requests` registra la necesidad, el contrato de propiedades, las alternativas y los criterios de aceptación. El operador puede consultar su estado en `GET /api/v1/registry/asset-requests/{id}`. La producción creativa puede detectar una capacidad faltante y dejarla pendiente de revisión.

Prepara nuevas implementaciones en un checkout aislado. Revisa su procedencia y licencia, sus propiedades, acciones, dependencias y resultados visuales. Una versión ejecutable registrada se incorpora a la lista estática de TypeScript mediante revisión de código y pasa las verificaciones de compilación y render. Verifica el catálogo generado con `pnpm --filter @apve/render-worker exec node --import tsx ../../scripts/export-registry.mts --check`. Los manifiestos y snapshots publicados se conservan para auditar producciones históricas.

Para resolver una solicitud con una versión desplegada, prepara un `QualityReport` con estado `passed`. Sus mediciones identifican `resourceId`, `resourceVersion` y `resourceContentHash`. Adjunta las referencias de la muestra y del artefacto revisados. Ejecuta la aprobación explícita desde una sesión de operador con `DATABASE_URL` configurada para APVE.

```powershell
python -m uv run --project backend --locked backend/scripts/approve_asset.py <request-id> interface.terminal 1.0.0 --reviewer <operador> --license-ref APVE-ORIGINAL --quality-report backend/examples/results/terminal-approval-report.json
```

La aprobación comprueba el registro estático, la licencia habilitada y las propiedades, acciones y capacidades solicitadas. La evidencia y la publicación se guardan en la misma transacción. Repetir la misma aprobación devuelve el estado ya publicado. En el entorno aislado, se aprobó una solicitud con la versión `interface.terminal@1.0.0` a partir del MP4 de tecnología y se renderizó un fotograma de un segundo plan declarativo con la misma versión. [Evidencia de aprobación](../../examples/results/terminal-approval-report.json) · [Plan de reutilización](../../examples/terminal-reuse.json) · [Fotograma de reutilización](../../examples/results/terminal-reuse-frame.png).

La validación de `interface.notification-banner@1.1.0` en el entorno aislado comprobó que el recurso nuevo quedaba fuera del catálogo activo y de la compilación normal hasta la aprobación de su solicitud. Se revisó una notificación de éxito y se publicó mediante el comando de operador, con auditoría de la licencia y del informe. Una segunda producción HTTP reutilizó la misma versión con texto nuevo y nivel de advertencia. Su snapshot contiene las dos versiones aprobadas que usa la escena y el MP4 final pasó la revisión multimedia. [Informe de aprobación](../../examples/results/notification-approval-report.json) · [Evidencia de reutilización](../../examples/results/notification-reuse-evidence.json) · [MP4 final](../../examples/results/notification-reuse.mp4).
