$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
$project = "apve-worker-proof-$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$compose = @('-p', $project, '-f', (Join-Path $repo 'compose.test.yaml'), '-f',
    (Join-Path $repo 'backend/docs/audits/production-workflow/evidence/compose.audit-test.override.yaml'))
$env:APVE_TEST_POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_TEST_RABBITMQ_PASSWORD = [guid]::NewGuid().ToString('N')
$env:APVE_TEST_AMQP_PORT = '26675'
$env:APVE_TEST_RABBITMQ_UI_PORT = '26676'
$env:APVE_DEPLOYMENT_TEST_AMQP = "amqp://apve_test:$($env:APVE_TEST_RABBITMQ_PASSWORD)@rabbitmq-test:5672/apve"
$started = $false

try {
    if (Get-NetTCPConnection -LocalPort 26675,26676 -State Listen -ErrorAction SilentlyContinue) {
        throw 'El puerto de la instancia aislada está ocupado.'
    }
    $started = $true
    docker compose @compose up -d --wait --wait-timeout 100 --no-deps rabbitmq-test
    @'
import asyncio
import os
from datetime import UTC, datetime

from apve.infrastructure.messaging.rabbit import RabbitBroker, inspect_topology
from apve.shared_kernel.contracts import MessageEnvelope


async def main():
    url = os.environ["APVE_DEPLOYMENT_TEST_AMQP"]
    broker = await RabbitBroker.connect(url)
    try:
        results = asyncio.Queue()
        envelope = {
            "message_id": "deployment-fixture-command",
            "message_type": "production.job",
            "schema_version": "1.0.0",
            "correlation_id": "deployment-fixture",
            "causation_id": None,
            "production_id": "deployment-fixture",
            "job_id": "deployment-fixture-compile",
            "plan_version": 1,
            "execution_version": 1,
            "idempotency_key": "deployment-fixture-compile:1",
            "attempt": 1,
            "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }
        command = MessageEnvelope.model_validate(envelope | {
            "payload": {
                "schemaVersion": "1.0.0", "id": envelope["job_id"],
                "productionId": envelope["production_id"], "type": "render.compile",
                "planVersion": 1, "executionVersion": 1, "productionVersion": 1,
                "snapshotId": None, "inputs": [],
            },
        })

        async def simulated_worker(incoming):
            assert incoming == command
            await broker.publish_result(MessageEnvelope.model_validate(envelope | {
                "message_id": "deployment-fixture-result",
                "message_type": "production.job-result",
                "causation_id": incoming.message_id,
                "payload": {
                    "schemaVersion": "1.0.0", "jobId": incoming.job_id,
                    "productionId": incoming.production_id, "planVersion": 1,
                    "executionVersion": 1, "status": "SUCCEEDED", "fencingToken": 1,
                    "artifacts": [], "diagnostics": [],
                },
            }))

        await broker.consume_results(results.put)
        await broker.consume_jobs("render.compile", simulated_worker, worker_id="deployment-fixture")
        topology = await inspect_topology(url, "http://rabbitmq-test:15672")
        assert "deployment-fixture:render.compile" in topology.consumers["apve.render.compile"]
        await broker.publish_command("render.compile.v1", command.wire())
        result = await asyncio.wait_for(results.get(), 10)
        assert result.message_type == "production.job-result"
        assert result.causation_id == command.message_id
        print("RabbitMQ aislado: binding, consumidor, comando y resultado confirmado.")
    finally:
        await broker.close()


asyncio.run(main())
'@ | docker run --rm -i --network "${project}_default" -e APVE_DEPLOYMENT_TEST_AMQP apve-backend:local python -
}
finally {
    if ($started) { docker compose @compose down rabbitmq-test }
    Remove-Item Env:APVE_DEPLOYMENT_TEST_AMQP,Env:APVE_TEST_POSTGRES_PASSWORD,Env:APVE_TEST_RABBITMQ_PASSWORD,
        Env:APVE_TEST_AMQP_PORT,Env:APVE_TEST_RABBITMQ_UI_PORT -ErrorAction SilentlyContinue
}
