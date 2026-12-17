"""Observe HTTP, PostgreSQL and RabbitMQ only in the Compose audit project."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import aio_pika
import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from sqlalchemy import make_url

from apve.bootstrap.api import create_app
from apve.bootstrap.config import ApiConfig
from apve.infrastructure.messaging.rabbit import RabbitBroker
from apve.shared_kernel.contracts import MessageEnvelope

HERE = Path(__file__).resolve().parent


async def capture_queue(url: str):
    broker = await aio_pika.connect(url)
    channel = await broker.channel()
    exchange = await channel.get_exchange("apve.commands")
    queue = await channel.declare_queue(exclusive=True, auto_delete=True)
    await queue.bind(exchange, routing_key="#")
    return broker, queue


async def take_commands(queue, expected: int) -> dict:
    results = {}
    async with asyncio.timeout(60):
        async with queue.iterator() as consumer:
            async for message in consumer:
                async with message.process():
                    body = json.loads(message.body)
                    results[body["production_id"]] = {
                        "exchange": message.exchange,
                        "routingKey": message.routing_key,
                        "body": body,
                    }
                if len(results) == expected:
                    return results
    raise AssertionError("Captura AMQP cerrada antes de tiempo")


async def send_fixture_result(url: str, envelope: dict) -> None:
    broker = await RabbitBroker.connect(url)
    try:
        await broker.publish_result(MessageEnvelope.model_validate(envelope))
    finally:
        await broker.close()


def simulate_creative_success(client: TestClient, config: ApiConfig, example: dict) -> dict:
    """A synthetic worker result exercises the API and broker without Codex."""
    command = example["amqp"]["body"]
    job = command["payload"]
    auth = {"Authorization": f"Bearer {config.token}"}
    lease = client.post(
        f"/internal/v1/jobs/{job['id']}/lease",
        headers=auth,
        json={"workerId": "auditoria-fixture", "attempt": command["attempt"]},
    )
    lease.raise_for_status()
    fence = lease.json()["fencingToken"]
    worker_input = client.get(f"/internal/v1/jobs/{job['id']}/input?fencing_token={fence}", headers=auth)
    worker_input.raise_for_status()
    work = worker_input.json()["workDirectory"]
    target = config.storage_root / work
    target.mkdir(parents=True)
    fixture = json.loads((HERE / "creative-provider-fixture.json").read_text(encoding="utf-8"))
    plan = fixture["results"][0]["normalizedPlan"]
    content = json.dumps(plan, ensure_ascii=False).encode()
    (target / "plan.json").write_bytes(content)
    result = {
        **command, "message_id": str(uuid4()), "message_type": "production.job-result",
        "causation_id": command["message_id"], "idempotency_key": f"result:{job['id']}:{fence}",
        "payload": {"schemaVersion": "1.0.0", "jobId": job["id"], "productionId": job["productionId"],
            "planVersion": job["planVersion"], "executionVersion": job["executionVersion"],
            "fencingToken": fence, "status": "SUCCEEDED", "artifacts": [{"id": str(uuid4()),
                "uri": f"{work}/plan.json", "sha256": hashlib.sha256(content).hexdigest(),
                "mediaType": "application/json", "byteSize": len(content)}]},
    }
    client.portal.call(send_fixture_result, config.rabbitmq_url, result)
    deadline = monotonic() + 12
    while monotonic() < deadline:
        state = client.get(f"/api/v1/productions/{job['productionId']}").json()
        if state["state"] == "COMPILING":
            return {"evidence": "JobResult sintético entregado por AMQP real, aceptado por la API y guardado en SQL.",
                "envelope": result, "state": state["state"], "planVersion": state["planVersion"],
                "workerInput": worker_input.json()}
        sleep(0.1)
    raise AssertionError("El resultado creativo sintético no avanzó a compilación")


def main() -> None:
    if os.getenv("APVE_ISOLATED_TEST") != "1":
        raise RuntimeError("La captura requiere la instalación desechable de auditoría")
    sql_url = make_url(os.environ["DATABASE_URL"])
    rabbit_url = os.environ["RABBITMQ_URL"]
    if (
        (sql_url.host, sql_url.port, sql_url.database, sql_url.username)
        != ("127.0.0.1", 25432, "apve", "apve_app")
        or not rabbit_url.startswith("amqp://apve_test:")
        or not rabbit_url.endswith("@127.0.0.1:25673/apve")
    ):
        raise RuntimeError("La captura solo se ejecuta contra los puertos desechables 25432 y 25673")
    captured = json.loads((HERE / "frontend-http.json").read_text(encoding="utf-8-sig"))
    all_rows = [*captured["matrix"], *[row for row in captured["edgeCases"] if row["audio"] == "generated" and row["input"] == "script"]]
    results = []
    with TemporaryDirectory(prefix="apve-audit-media-") as workdir:
        config = ApiConfig(os.environ["DATABASE_URL"], rabbit_url, Path(workdir), uuid4().hex)
        with TestClient(create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}) as client:
            assert client.get("/health/ready").status_code == 200
            broker, queue = client.portal.call(capture_queue, rabbit_url)
            try:
                project = client.post("/api/v1/projects", json={"name": "Auditoría sintética"})
                project.raise_for_status()
                project_id = project.json()["id"]
                for row in all_rows:
                    request = row["calls"][0]["body"]
                    created = client.post("/api/v1/productions", json={**request, "projectId": project_id})
                    created.raise_for_status()
                    production_id = created.json()["id"]
                    plan_call = next((c for c in row["calls"] if c["path"].endswith("/plans")), None)
                    if plan_call is not None:
                        plan = client.post(f"/api/v1/productions/{production_id}/plans", json=plan_call["body"])
                        plan.raise_for_status()
                    started = client.post(f"/api/v1/productions/{production_id}/start")
                    started.raise_for_status()
                    results.append({"mode": row["mode"], "input": row["input"], "audio": row["audio"],
                        "http": {"create": created.status_code, "start": started.status_code, "state": started.json()["state"]},
                        "id": production_id})
                messages = client.portal.call(take_commands, queue, len(results))
                pg = sql_url.set(drivername="postgresql").render_as_string(hide_password=False)
                with psycopg.connect(pg, row_factory=dict_row) as cn:
                    for row in results:
                        prod_id = row["id"]
                        row["postgres"] = cn.execute(
                            "SELECT brief, state, version, plan_version, execution_version, workflow_type, snapshot_id "
                            "FROM production.productions WHERE id=%s",
                            (prod_id,),
                        ).fetchone()
                        row["plan"] = cn.execute(
                            "SELECT version, plan FROM production.plan_versions WHERE production_id=%s ORDER BY version DESC LIMIT 1",
                            (prod_id,),
                        ).fetchone()
                        row["eventTypes"] = cn.execute(
                            "SELECT sequence, data->>'type' AS type, data->'payload'->>'state' AS state "
                            "FROM production.state_events WHERE production_id=%s ORDER BY sequence",
                            (prod_id,),
                        ).fetchall()
                        row["amqp"] = messages[prod_id]
                example = next(row for row in results if row["mode"] == "ASSISTED" and row["input"] == "prompt")
                synthetic_result = simulate_creative_success(client, config, example)
            finally:
                client.portal.call(broker.close)
    print(json.dumps(
        {"evidence": "HTTP, PostgreSQL y entrega AMQP reales en Compose desechable. Sin consumidores creativos ni de render.",
         "combinations": results, "syntheticCreativeResult": synthetic_result}, ensure_ascii=False, indent=2
    ))


if __name__ == "__main__":
    main()
