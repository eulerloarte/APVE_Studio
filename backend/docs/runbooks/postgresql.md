# PostgreSQL de APVE

## Confirmar la instancia central

Ejecuta la inspección en el host del contenedor. Confirma nombre, imagen, estado, puerto publicado y alias de red con los metadatos de Docker. El puerto interno esperado es `5432`.

La instalación local usa `postgres_central`, del proyecto Compose `base_datos`. Desde Windows se conecta a `127.0.0.1:5433`. Desde la red Docker `red-central-infra` se conecta a `postgres_central:5432`.

```bash
docker context show
docker ps -a --filter name=postgres_central --format '{{.Names}} {{.Image}} {{.Status}} {{.Ports}}'
docker port postgres_central 5432/tcp
docker inspect --format '{{json .NetworkSettings.Networks}}' postgres_central
```

Tras verificar el contenedor, configura `APVE_BOOTSTRAP_DATABASE_URL` desde un almacén de secretos o una sesión administrativa autorizada. Usa una URI directa `postgresql://` con host, puerto, usuario y base de mantenimiento `postgres`. Para acceder a Docker desde el host usa el puerto publicado comprobado. La inspección devuelve versión, dirección, puerto interno, identidad del servidor, presencia de la base y nombres de roles APVE. Compara estos valores con el destino autorizado y registra el identificador.

```powershell
python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py inspect
```

## Aprovisionar y migrar

Configura dos secretos diferentes de al menos 16 caracteres en `APVE_MIGRATOR_PASSWORD` y `APVE_APP_PASSWORD`. Si quedan roles por crear, una sesión interactiva puede pedir las contraseñas sin eco. El bootstrap siempre exige confirmar `--expected-system-id` y limita las operaciones a la base `apve`, los roles `apve_migrator` y `apve_app` y los esquemas propiedad de APVE.

```powershell
python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py apply --expected-system-id $env:APVE_POSTGRES_SYSTEM_ID
```

El informe identifica cambios y verifica que la metadata del catálogo de otras bases permanezca igual. El campo `runtime_other_database_connect_acl_count` mide bases ajenas con `CONNECT` efectivo por ACL. La posibilidad de iniciar una sesión también depende de `pg_hba.conf` y la red. Si el conteo es mayor que cero y se exige aislamiento estricto, pide al operador una política de acceso específica para APVE. Una discrepancia de propietario, membresía o ACL hace que el bootstrap termine con error y conserve el objeto existente.

Configura `DATABASE_URL` con `apve_app` y `MIGRATION_DATABASE_URL` con `apve_migrator`. Usa `postgresql+psycopg://`, `apve` como base y credenciales codificadas en el URI. Ejecuta Alembic desde `backend/` en una sesión con `MIGRATION_DATABASE_URL` y `APVE_POSTGRES_SYSTEM_ID`.

```powershell
Push-Location backend
python -m uv run --locked alembic upgrade head
Pop-Location
```

La conexión de ejecución usa `apve_app`, con acceso a los esquemas de APVE para operaciones de datos ordinarias. La conexión de migración usa `apve_migrator`, que comprueba la identidad del servidor mediante `pg_control_system()` y el nombre de la base antes de ejecutar cambios.

## Ejecutar la API y Alembic en Docker

El proyecto Compose `apve` agrupa RabbitMQ, la API y Studio. PostgreSQL conserva su proyecto `base_datos` y la base lógica `apve` se aprovisiona allí antes de migrar. La API y el servicio puntual `migrate` usan la imagen `apve-backend:local`. Ambos alcanzan PostgreSQL a través de la red externa `red-central-infra`. El broker se resuelve como `rabbitmq:5672` desde la API.

Completa `APVE_POSTGRES_NETWORK`, `APVE_CONTAINER_DATABASE_URL` con `apve_app`, `APVE_CONTAINER_RABBITMQ_URL`, `APVE_RABBITMQ_PASSWORD` y `APVE_INTERNAL_TOKEN` en `.env`. `APVE_CONTAINER_MIGRATION_DATABASE_URL` con `apve_migrator` y `APVE_POSTGRES_SYSTEM_ID` son necesarios al ejecutar el trabajo de migración. Las dos URL de PostgreSQL del contenedor apuntan a `postgres_central:5432/apve`. Usa `APVE_API_RUNTIME_UID` y `APVE_API_RUNTIME_GID` en Linux si necesitas alinearlos con el dueño de `var/media`.

Desde Git Bash, crea el directorio compartido y construye la imagen. Ejecuta `migrate` antes del arranque inicial de la API y al aplicar nuevas revisiones.

```bash
mkdir -p var/media
docker compose -f compose.yaml -f compose.backend.yaml build api studio
docker compose -f compose.yaml -f compose.backend.yaml run --rm --no-deps migrate
docker compose -f compose.yaml -f compose.backend.yaml up --wait -d rabbitmq api studio
curl -fsS http://127.0.0.1:8000/health/ready
```

`migrate` pertenece al perfil `migrations`. `run --rm` lo activa por nombre y elimina el contenedor al terminar. La API arranca con `apve_app`. El trabajo puntual usa solo la red de PostgreSQL y sus credenciales de migración. [Perfiles de Docker Compose](https://docs.docker.com/compose/how-tos/profiles/)

Studio queda en `http://127.0.0.1:3001`. Su imagen incorpora `NEXT_PUBLIC_APVE_API_URL` al compilar. Para renderizar y descargar desde Studio, arranca los workers de render y calidad desde el host. Comparten `var/media` con la API mediante `APVE_STORAGE_DIR=./var/media`. [Flujo integrado con Studio](generator-local.md#flujo-integrado-con-studio)

## Integración desechable

Configura `APVE_TEST_POSTGRES_PASSWORD` y `APVE_TEST_RABBITMQ_PASSWORD` con secretos de prueba. El proyecto `apve-integration` usa PostgreSQL en `127.0.0.1:15432`, AMQP en `127.0.0.1:15673` y almacenamiento temporal de contenedores. Aplica el mismo bootstrap contra `postgres` como `apve_test_admin`, exporta las credenciales de runtime y migración del entorno de prueba y ejecuta las migraciones. La URI AMQP usa `apve_test` y el vhost `apve`.

```powershell
docker compose -f compose.test.yaml up --wait -d
pnpm test-integration
docker compose -f compose.test.yaml down
```

## Copia y recuperación

Mantén un respaldo `pg_dump --format=custom` de `apve` con una identidad de lectura autorizada, acompañado por inventario de artefactos, hashes, versión de esquema y fecha UTC. Proporciona la conexión con un servicio de libpq o un mecanismo de secretos autorizado.

```powershell
pg_dump --dbname=service=apve-backup --format=custom --file=apve-backup.dump
pg_restore --list apve-backup.dump
```

Ensaya `pg_restore` en una instancia desechable con `apve` preparado y verifica contenido, propietarios, permisos, revisiones y correspondencia de hashes con los artefactos. Una restauración real exige confirmar una ventana y destino exclusivos de APVE con el operador, preservar el estado previo y validar el servicio restaurado antes de reanudar workers.
