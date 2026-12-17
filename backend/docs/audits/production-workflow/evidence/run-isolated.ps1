$ErrorActionPreference = 'Stop'
$auditProject = 'apve-audit-production-workflow'
$auditFolder = 'backend/docs/audits/production-workflow/evidence'
$auditCompose = @('-p', $auditProject, '-f', 'compose.test.yaml', '-f', "$auditFolder/compose.audit-test.override.yaml")
$env:APVE_TEST_POSTGRES_PORT = '25432'
$env:APVE_TEST_AMQP_PORT = '25673'
$env:APVE_TEST_POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_TEST_RABBITMQ_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_APP_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_MIGRATOR_PASSWORD = [guid]::NewGuid().ToString('N')
$env:PYTHONIOENCODING = 'utf-8'

function Confirm-Command {
    param([string]$Operation)
    if ($LASTEXITCODE -ne 0) { throw "$Operation falló con código $LASTEXITCODE" }
}

$auditExisting = @(docker ps -a -q --filter "label=com.docker.compose.project=$auditProject")
Confirm-Command 'Comprobación del proyecto de prueba'
if ($auditExisting.Count -ne 0) { throw 'El proyecto Docker de auditoría ya existe.' }
$auditListening = @(Get-NetTCPConnection -LocalPort 25432,25673 -State Listen -ErrorAction SilentlyContinue)
if ($auditListening.Count -ne 0) { throw 'Alguno de los puertos exclusivos de auditoría está ocupado.' }

try {
    docker compose @auditCompose up --wait --wait-timeout 100 -d
    Confirm-Command 'Inicio del PostgreSQL y RabbitMQ desechables'
    $env:APVE_BOOTSTRAP_DATABASE_URL = "postgresql://apve_test_admin:${env:APVE_TEST_POSTGRES_PASSWORD}@127.0.0.1:25432/postgres"
    $auditIdentity = python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py inspect
    Confirm-Command 'Inspección de identidad PostgreSQL desechable'
    $env:APVE_POSTGRES_SYSTEM_ID = ($auditIdentity | ConvertFrom-Json).system_identifier
    python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py apply --expected-system-id $env:APVE_POSTGRES_SYSTEM_ID | Out-Null
    Confirm-Command 'Bootstrap PostgreSQL desechable'
    $env:MIGRATION_DATABASE_URL = "postgresql+psycopg://apve_migrator:${env:APVE_MIGRATOR_PASSWORD}@127.0.0.1:25432/apve"
    $env:DATABASE_URL = "postgresql+psycopg://apve_app:${env:APVE_APP_PASSWORD}@127.0.0.1:25432/apve"
    $env:APVE_TEST_DATABASE_URL = $env:DATABASE_URL
    $env:RABBITMQ_URL = "amqp://apve_test:${env:APVE_TEST_RABBITMQ_PASSWORD}@127.0.0.1:25673/apve"
    $env:APVE_TEST_RABBITMQ_URL = $env:RABBITMQ_URL
    $env:APVE_ISOLATED_TEST = '1'
    python -m uv run --project backend --locked alembic -c backend/alembic.ini upgrade head
    Confirm-Command 'Migraciones desechables'
    $auditCapture = python -m uv run --project backend --locked python "$auditFolder/probe-isolated.py"
    Confirm-Command 'Captura HTTP, SQL y RabbitMQ'
    $auditCapture | Set-Content -Encoding utf8 "$auditFolder/isolated-http-amqp.json"
    python -m uv run --project backend --locked pytest backend -m integration
    Confirm-Command 'Pruebas de integración'
}
catch {
    docker compose @auditCompose logs --tail 18 rabbitmq-test
    throw
}
finally {
    docker compose @auditCompose down
    Confirm-Command 'Retiro del proyecto desechable'
}
