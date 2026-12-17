param([switch]$Studio)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$testProject = "apve-readiness-$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$testCompose = @('-p', $testProject, '-f', 'compose.test.yaml', '-f',
    'backend/docs/audits/production-workflow/evidence/compose.audit-test.override.yaml')
$env:APVE_TEST_POSTGRES_PORT = '26432'
$env:APVE_TEST_AMQP_PORT = '26673'
$env:APVE_TEST_RABBITMQ_UI_PORT = '26674'
$env:APVE_TEST_POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_TEST_RABBITMQ_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_APP_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_MIGRATOR_PASSWORD = [guid]::NewGuid().ToString('N')

$listening = @(Get-NetTCPConnection -LocalPort 26432,26673,26674 -State Listen -ErrorAction SilentlyContinue)
if ($listening.Count -gt 0) { throw 'Algún puerto de la prueba aislada está ocupado.' }
if ($Studio) {
    if (Get-NetTCPConnection -LocalPort 3102 -State Listen -ErrorAction SilentlyContinue) {
        throw 'El puerto aislado de Studio está ocupado.'
    }
    $env:APVE_E2E_READINESS = '1'
    if (!$env:APVE_E2E_BROWSER) {
        $env:APVE_E2E_BROWSER = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
    }
} else {
    $env:APVE_E2E_READINESS = '0'
}

try {
    docker compose @testCompose up --wait --wait-timeout 100 -d
    $env:APVE_BOOTSTRAP_DATABASE_URL = "postgresql://apve_test_admin:${env:APVE_TEST_POSTGRES_PASSWORD}@127.0.0.1:26432/postgres"
    $testIdentity = python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py inspect
    $env:APVE_POSTGRES_SYSTEM_ID = ($testIdentity | ConvertFrom-Json).system_identifier
    python -m uv run --project backend --locked backend/scripts/bootstrap_postgres.py apply --expected-system-id $env:APVE_POSTGRES_SYSTEM_ID | Out-Null
    $env:MIGRATION_DATABASE_URL = "postgresql+psycopg://apve_migrator:${env:APVE_MIGRATOR_PASSWORD}@127.0.0.1:26432/apve"
    $env:DATABASE_URL = "postgresql+psycopg://apve_app:${env:APVE_APP_PASSWORD}@127.0.0.1:26432/apve"
    $env:APVE_TEST_DATABASE_URL = $env:DATABASE_URL
    $env:RABBITMQ_URL = "amqp://apve_test:${env:APVE_TEST_RABBITMQ_PASSWORD}@127.0.0.1:26673/apve"
    $env:APVE_TEST_RABBITMQ_URL = $env:RABBITMQ_URL
    $env:APVE_RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:26674'
    $env:APVE_ISOLATED_TEST = '1'
    python -m uv run --project backend --locked alembic -c backend/alembic.ini upgrade head
    pnpm test-integration -s
}
finally {
    docker compose @testCompose down
}
