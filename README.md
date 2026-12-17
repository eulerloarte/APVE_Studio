# APVE Generator

Motor procedural para crear videos a partir de planes de escena, texto y datos. APVE Generator admite producción manual con componentes reutilizables. El formato objetivo es video vertical 1080 × 1920 a 30 FPS con H.264 y audio AAC.

## Instalación

Para desarrollo nativo, usa Python 3.12, Node.js 24, la versión de pnpm declarada en `package.json`, FFmpeg y FFprobe. Desde la raíz del repositorio:

```powershell
python -m pip install uv
pnpm bootstrap
pnpm check
```

## Infraestructura local

Copia `.env.example` en `.env` para la interpolación de Compose y proporciona a cada proceso sus propias credenciales. Usa URI con credenciales codificadas y reserva la sesión de administración para el aprovisionamiento.

Antes de arrancar los procesos que dependen de PostgreSQL, verifica la instancia central y aprovisiona la base independiente `apve`. El procedimiento cubre la comprobación de identidad, los roles, Alembic, el entorno desechable y la recuperación. [Runbook de PostgreSQL](backend/docs/runbooks/postgresql.md)

El proyecto Compose `apve` administra Studio, la API, RabbitMQ y los cuatro workers. Prepara los directorios de modelos, medios y sesión de Codex y revisa las colas antes de activar consumidores. Studio abre en `http://127.0.0.1:3001`. [Despliegue y diagnóstico de workers](backend/docs/audits/worker-deployment/README.md)

```powershell
docker compose up -d --wait
docker compose ps
```

El servicio puntual `migrate` comparte la imagen de la API y aplica las revisiones con `apve_migrator` cuando corresponda. [Arranque en Docker](backend/docs/runbooks/postgresql.md#ejecutar-la-api-y-alembic-en-docker)

## Producción y Studio

Genera un MP4 desde un plan JSON, usa el editor local o ejecuta el flujo completo con PostgreSQL, RabbitMQ y los workers. El [runbook de Generator](backend/docs/runbooks/generator-local.md) incluye los comandos de render, producción, narración e importación de datos. Los [benchmarks](backend/docs/benchmarks/generator.md) enlazan los videos, fotogramas y mediciones.

En **Nueva producción → Asistido → Tipologías de nicho** puedes combinar Técnico de consola, Historia tecnológica, Comparativas de negocio y Análisis y guía. **Automático** deja que la planificación determine el lenguaje visual de cada escena. [Taxonomía y compatibilidad de CP-01](backend/docs/audits/cp-01/README.md#tipologías-de-nicho)

## Verificación

`pnpm check` ejecuta los controles de código, arquitectura, tipos, pruebas unitarias y compilación. `pnpm test-integration` utiliza infraestructura aislada. El [mapa de funcionalidades](backend/docs/feature-map/generator.md) relaciona las pruebas y artefactos con sus módulos.

## Arquitectura

- [Mapa de contextos](backend/docs/architecture/context-map.md)
- [Decisiones arquitectónicas](backend/docs/adr/README.md)
- [Mensajería y recuperación](backend/docs/runbooks/rabbitmq.md)
- [Audio local y correcciones de narración](backend/docs/runbooks/audio.md)
- [Estado de fases y evidencia](backend/docs/architecture/progress.md)
