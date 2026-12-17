import asyncio
import hashlib
import json
import os
import socket
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from httpx2 import Response as ClientResponse
from sqlalchemy import make_url

from apve.bootstrap import api as api_module
from apve.bootstrap.api import create_app
from apve.bootstrap.chatgpt import ChatGPTAccess, ChatGPTModel, ChatGPTStatus
from apve.bootstrap.config import ApiConfig
from apve.infrastructure.database.connection import verified_url
from apve.infrastructure.messaging.rabbit import RabbitBroker, inspect_topology
from apve.infrastructure.messaging.worker import WorkContext, WorkerSession, report_availability
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.analytics.public import import_dataset
from apve.modules.production.public import Conflict, ReadinessIssue
from apve.modules.quality.public import validate_video
from apve.modules.registry.public import KnowledgeStore, RegistryError, extract_patterns
from apve.shared_kernel.contracts import (
    ArtifactReference,
    ChatGPTNarrativeSettings,
    CompiledVideoDSL,
    CreativeAssembly,
    CreativeKnowledge,
    CreativePlan,
    CreativeWorkUnit,
    KnowledgeStatus,
    MessageEnvelope,
    NarrationTimeline,
    NarrativePlan,
    ProductionJob,
)

pytestmark = pytest.mark.integration
_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _active_job(database_url: str, production_id: str) -> tuple[str, int, str]:
    dsn = make_url(verified_url(database_url, "apve_app")).set(drivername="postgresql")
    with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
        row = connection.execute(
            """SELECT id, attempt, correlation_id FROM production.jobs
                                 WHERE production_id = %s ORDER BY created_at DESC LIMIT 1""",
            (production_id,),
        ).fetchone()
    assert row is not None
    return str(row[0]), int(row[1]), str(row[2])


async def _publish(url: str, envelope: MessageEnvelope) -> None:
    async with asyncio.timeout(10):
        broker = await RabbitBroker.connect(url)
        try:
            await broker.publish_result(envelope)
            await broker.publish_result(envelope)
        finally:
            await broker.close()


def _wait_state(client: TestClient, production_id: str, state: str) -> dict[str, object]:
    for _ in range(40):
        response = client.get(f"/api/v1/productions/{production_id}")
        response.raise_for_status()
        result = cast(dict[str, object], response.json())
        if result["state"] == state:
            return result
        time.sleep(0.1)
    raise AssertionError(f"Production did not reach {state}")


def _configuration(tmp_path: Path) -> ApiConfig:
    if os.getenv("APVE_ISOLATED_TEST") != "1":
        pytest.skip("Set APVE_ISOLATED_TEST=1 only with disposable PostgreSQL and RabbitMQ")
    return ApiConfig(
        os.environ["DATABASE_URL"],
        os.environ["RABBITMQ_URL"],
        tmp_path,
        uuid4().hex,
        os.environ.get("APVE_RABBITMQ_MANAGEMENT_URL"),
    )


@contextmanager
def _workers(
    client: TestClient,
    config: ApiConfig,
    checks: dict[str, str | None],
    *,
    voices: tuple[str, ...] = (),
    chatgpt: bool = False,
    codex_models: tuple[dict[str, object], ...] = (),
) -> Generator[RabbitBroker]:
    worker_id = f"test-{uuid4()}"

    async def connect() -> RabbitBroker:
        async def discard(_: MessageEnvelope) -> None:
            pass

        broker = await RabbitBroker.connect(config.rabbitmq_url)
        try:
            for kind in checks:
                await broker.consume_jobs(kind, discard, worker_id=worker_id)
            async with asyncio.timeout(8):
                while True:
                    topology = await inspect_topology(
                        config.rabbitmq_url, config.rabbitmq_management_url
                    )
                    if all(
                        f"{worker_id}:{kind}" in topology.consumers.get(f"apve.{kind}", set())
                        for kind in checks
                    ):
                        return broker
                    await asyncio.sleep(0.15)
        except BaseException:
            await broker.close()
            raise

    assert client.portal is not None
    broker = client.portal.call(connect)
    try:
        client.put(
            "/internal/v1/workers/availability",
            headers={"Authorization": f"Bearer {config.token}"},
            json={
                "workerId": worker_id,
                "checks": checks,
                "voices": list(voices),
                "chatgptNarrativeSettings": chatgpt,
                "codexModels": list(codex_models),
            },
        ).raise_for_status()
        yield broker
    finally:
        client.portal.call(broker.close)


def _create(
    client: TestClient,
    mode: str,
    *,
    plan: bool = False,
    project_id: str | None = None,
    narrative_provider: str | None = None,
    **options: object,
) -> dict[str, object]:
    if project_id is None:
        project = client.post("/api/v1/projects", json={"name": "Production readiness integration"})
        project.raise_for_status()
        project_id = str(project.json()["id"])
    response = client.post(
        "/api/v1/productions",
        json={
            "projectId": project_id,
            "brief": {
                "schemaVersion": "1.0.0",
                "topic": "Control de entrega",
                "objective": "Verificar órdenes",
                "audience": "Equipo APVE",
                "language": "es",
                "targetDurationSeconds": 60,
                "mode": mode,
                "audioMode": "none",
                **options,
            },
            **({"plan": _PLAN, "planOrigin": "reused"} if plan else {}),
            **({"narrativeProvider": narrative_provider} if narrative_provider else {}),
        },
    )
    response.raise_for_status()
    return cast(dict[str, object], response.json())


def _action(
    client: TestClient,
    item: dict[str, object],
    action: str,
    *,
    retry: bool = False,
    chatgpt_narrative: dict[str, object] | None = None,
    codex_selection: dict[str, object] | None = None,
) -> ClientResponse:
    return client.post(
        f"/api/v1/productions/{item['id']}/{'retry' if retry else 'start'}",
        json={
            "action": action,
            "expectedVersion": item["version"],
            **({"expectedPlanVersion": item["planVersion"]} if action != "generate" else {}),
            **({"chatgptNarrative": chatgpt_narrative} if chatgpt_narrative else {}),
            **({"codexSelection": codex_selection} if codex_selection else {}),
        },
    )


_PLAN: dict[str, object] = {
    "schemaVersion": "1.0.0",
    "title": "Control de entrega",
    "narrative": "Plan del proveedor simulado",
    "scenes": [
        {
            "id": "inicio",
            "narrativePurpose": "Introducción",
            "strategy": "composition",
            "targetDurationSeconds": 60,
            "narration": "Este es el guion aprobado.",
            "layers": [],
        }
    ],
}
_RENDER_CHECKS: dict[str, str | None] = {
    "render.compile": None,
    "render.preview": None,
    "render.final": None,
    "quality.validate": None,
}


def _deliver_plan(
    client: TestClient,
    config: ApiConfig,
    item: dict[str, object],
    plan: dict[str, object] = _PLAN,
    *,
    filename: str = "plan.json",
    status: str = "SUCCEEDED",
    inspect_input: bool = False,
    chatgpt_access: int | None = None,
    controlled: bool = False,
    send_stale_receipt: bool = False,
    cinematic: bool = False,
    damage_sync: bool = False,
    media: Path | None = None,
) -> dict[str, object] | None:
    production = str(item["id"])
    job, attempt, correlation = _active_job(config.database_url, production)
    response = client.post(
        f"/internal/v1/jobs/{job}/lease",
        headers={"Authorization": f"Bearer {config.token}"},
        json={"workerId": "fake-creative", "attempt": attempt},
    )
    response.raise_for_status()
    fence = int(response.json()["fencingToken"])
    observed = None
    if inspect_input or controlled or cinematic:
        inputs = client.get(
            f"/internal/v1/jobs/{job}/input",
            params={"fencing_token": fence},
            headers={"Authorization": f"Bearer {config.token}"},
        )
        inputs.raise_for_status()
        observed = cast(dict[str, object], inputs.json())
    receipt: dict[str, object] | None = None
    if controlled or cinematic:
        assert observed is not None
        if "creativeWorkUnit" in observed:
            unit = CreativeWorkUnit.model_validate(observed["creativeWorkUnit"])
            assert unit.state == "RUNNING"
            denied = client.post(
                f"/internal/v1/creative/{job}/reserve",
                headers={"Authorization": f"Bearer {config.token}"},
                json={
                    "id": str(uuid4()),
                    "fencingToken": fence,
                    "contextTokens": 30,
                    "candidateCount": 0,
                    "operation": "narrative" if unit.stage == "T01" else "plan",
                },
            )
            assert denied.status_code == 409
        if status == "SUCCEEDED":
            worker = _FRONTEND.parent / "backend" / "workers" / "creative"
            filename_ts = (
                "test/run-cp04-fixture.ts" if cinematic else "test/run-controlled-fixture.ts"
            )
            simulated = subprocess.run(
                ["node", "--import", "tsx", filename_ts],
                cwd=worker,
                input=json.dumps({"input": observed, "fixture": plan, "damageSync": damage_sync}),
                encoding="utf-8",
                check=False,
                timeout=25,
                capture_output=True,
            )
            assert simulated.returncode == 0, simulated.stderr
            outcome = cast(dict[str, object], json.loads(simulated.stdout))
            receipt = cast(dict[str, object] | None, outcome.get("receipt"))
            filename = str(outcome["filename"]) if cinematic else filename
            plan = cast(dict[str, object], outcome["value" if cinematic else "proposal"])
    if chatgpt_access is not None:
        access_path = f"/internal/v1/jobs/{job}/chatgpt-access"
        params = {"fencing_token": fence}
        assert client.get(access_path, params=params).status_code == 401
        access = client.get(
            access_path, params=params, headers={"Authorization": f"Bearer {config.token}"}
        )
        assert access.status_code == chatgpt_access
        if access.is_success:
            assert access.headers["cache-control"] == "no-store"
            assert access.json() == {
                "accessToken": "fake-credential",
                "model": "fake-narrator",
                "reasoningEffort": "high",
            }
    uri = f"jobs/{job}/{fence}/{filename}"
    path = config.storage_root / uri
    path.parent.mkdir(parents=True, exist_ok=True)
    document = media.read_bytes() if media else json.dumps(plan).encode()
    path.write_bytes(document)
    message: dict[str, object] = {
        "message_id": str(uuid4()),
        "message_type": "production.job-result",
        "schema_version": "1.0.0",
        "correlation_id": correlation,
        "causation_id": None,
        "production_id": production,
        "job_id": job,
        "plan_version": item["planVersion"],
        "execution_version": item["executionVersion"],
        "idempotency_key": f"{job}:{fence}",
        "attempt": attempt,
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "payload": {
            "schemaVersion": "1.0.0",
            "jobId": job,
            "productionId": production,
            "planVersion": item["planVersion"],
            "executionVersion": item["executionVersion"],
            "status": status,
            "fencingToken": fence,
            "artifacts": [
                {
                    "id": str(uuid4()),
                    "uri": uri,
                    "sha256": hashlib.sha256(document).hexdigest(),
                    "byteSize": len(document),
                    "mediaType": "video/mp4" if media else "application/json",
                }
            ]
            if status == "SUCCEEDED"
            else [],
            **({"creativeUnit": receipt} if receipt is not None else {}),
        },
    }
    if send_stale_receipt:
        assert (
            receipt is not None and isinstance(receipt["revision"], int) and receipt["revision"] > 1
        )
        stale = message | {
            "message_id": str(uuid4()),
            "payload": cast(dict[str, object], message["payload"])
            | {
                "creativeUnit": receipt | {"revision": receipt["revision"] - 1},
            },
        }
        asyncio.run(_publish(config.rabbitmq_url, MessageEnvelope.model_validate(stale)))
    asyncio.run(_publish(config.rabbitmq_url, MessageEnvelope.model_validate(message)))
    return observed


_UNITS = (
    ("inicio", "Presentar el medidor"),
    ("pausa", "Pausa visual"),
    ("final", "Comparar lecturas"),
)
_NARRATIVE: dict[str, object] = {
    "schemaVersion": "1.0.0",
    "narrative": "Una apertura, una pausa y un cierre",
    "units": [
        {
            "id": identifier,
            "narrativePurpose": purpose,
            "estimatedDurationSeconds": 25,
            "datasetIds": [],
            "intent": {"silent": True} if identifier == "pausa" else {},
        }
        for identifier, purpose in _UNITS
    ],
}
_COMPOSITION: dict[str, object] = _PLAN | {
    "scenes": [
        {
            "id": identifier,
            "narrativePurpose": "Texto de propuesta audiovisual descartable",
            "strategy": "composition",
            "targetDurationSeconds": 5,
            "narration": "Alteración",
            "layers": [
                {
                    "componentId": "typography.animated-title",
                    "version": "1.0.0",
                    "props": {"text": purpose},
                }
            ],
        }
        for identifier, purpose in _UNITS
    ],
}


def test_provider_workflow_commits_narrative_and_retries_only_composition(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        catalog = client.get("/api/v1/creative/providers")
        assert catalog.json()["chatGPT"]["authorization"] == "unverified"
        blocked = _create(client, "ASSISTED", narrative_provider="CHATGPT")
        unavailable = _action(client, blocked, "generate")
        assert unavailable.status_code == 503
        assert unavailable.json()["issues"][0]["code"] == "CHATGPT_PLAN_AUTHORIZATION_UNVERIFIED"
        script = " Abre el plano.\nCierra con la respuesta. "
        start = _create(
            client,
            "ASSISTED",
            narrative_provider="CODEX_SDK",
            script=script,
            narrativeDescription="Conserva la pausa.",
        )
        assert (
            client.get(f"/api/v1/productions/{start['id']}").json()["brief"]["creativeSettings"][
                "narrativeProvider"
            ]
            == "CODEX_SDK"
        )
        assert _action(client, start, "generate").status_code == 503
        with _workers(client, config, {"creative.compose": None, "creative.narrative": None}):
            identifier = str(start["id"])
            started = _action(client, start, "generate")
            assert started.status_code == 202
            planning = _wait_state(client, identifier, "PLANNING")
            narrative_job = _active_job(config.database_url, identifier)[0]
            inputs = _deliver_plan(
                client, config, planning, _NARRATIVE, filename="narrative.json", inspect_input=True
            )
            assert inputs is not None and inputs["jobKind"] == "creative.narrative"
            assert "creativeCatalog" not in inputs and "narrativePlan" not in inputs
            for _ in range(50):
                if _active_job(config.database_url, identifier)[0] != narrative_job:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("La planificación audiovisual no se programó")
            composing = _wait_state(client, identifier, "PLANNING")
            first = _deliver_plan(
                client, config, composing, status="WAITING_FOR_QUOTA", inspect_input=True
            )
            assert first is not None and first["jobKind"] == "creative.compose"
            waiting = _wait_state(client, identifier, "WAITING_FOR_QUOTA")
            assert _action(client, waiting, "generate", retry=True).status_code == 202
            retry = _wait_state(client, identifier, "PLANNING")
            second = _deliver_plan(client, config, retry, _COMPOSITION, inspect_input=True)
            assert second is not None and second["jobKind"] == "creative.compose"
            assert second["narrativePlan"] == first["narrativePlan"]
            final = _wait_state(client, identifier, "PLAN_VALIDATED")
            assert _action(client, final, "render").status_code == 409
            plan = client.get(f"/api/v1/productions/{identifier}/plans").json()[0]["plan"]
            assert "".join(scene.get("narration", "") for scene in plan["scenes"]) == script
            assert plan["scenes"][1]["narrativeTrace"]["delivery"] == "silent"
            assert plan["scenes"][0]["narrativePurpose"] == _UNITS[0][1]


def test_controlled_creative_units_reuse_checkpoints_and_reject_obsolete_results(
    tmp_path: Path,
) -> None:
    config = replace(_configuration(tmp_path), controlled_creative_pipeline=True)
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        expected_profile = {
            "typologies": ["tecnico-consola", "analisis-y-guia"],
            "factualPolicy": "REPORT",
        }
        item = _create(
            client,
            "ASSISTED",
            narrative_provider="CODEX_SDK",
            narrativeDescription="Conserva la pausa.",
            narrativeProfile=expected_profile,
        )
        assert cast(dict[str, object], item["brief"])["narrativeProfile"] == expected_profile
        identifier = str(item["id"])
        with _workers(client, config, {"creative.compose": None, "creative.narrative": None}):
            started = _action(client, item, "generate")
            assert started.status_code == 202
            planning = _wait_state(client, identifier, "PLANNING")
            narrative_job = _active_job(config.database_url, identifier)[0]
            narrative = _deliver_plan(
                client, config, planning, _NARRATIVE, filename="narrative.json", controlled=True
            )
            assert narrative is not None
            assert (
                cast(dict[str, object], narrative["brief"])["narrativeProfile"] == expected_profile
            )
            assert CreativeWorkUnit.model_validate(narrative["creativeWorkUnit"]).stage == "T01"
            for _ in range(50):
                if _active_job(config.database_url, identifier)[0] != narrative_job:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("T06 did not pass its dependency barrier")
            composing = _wait_state(client, identifier, "PLANNING")
            failed = _deliver_plan(
                client, config, composing, status="WAITING_FOR_QUOTA", controlled=True
            )
            assert failed is not None and failed["creativeCatalog"]
            waiting = _wait_state(client, identifier, "WAITING_FOR_QUOTA")
            assert _action(client, waiting, "generate", retry=True).status_code == 202
            retry = _wait_state(client, identifier, "PLANNING")
            accepted = _deliver_plan(
                client, config, retry, _COMPOSITION, controlled=True, send_stale_receipt=True
            )
            assert accepted is not None
            initial_unit = CreativeWorkUnit.model_validate(failed["creativeWorkUnit"])
            final_unit = CreativeWorkUnit.model_validate(accepted["creativeWorkUnit"])
            assert (
                initial_unit.id == final_unit.id
                and initial_unit.revision + 1 == final_unit.revision
            )
            assert initial_unit.dependency_hash == final_unit.dependency_hash
            assert accepted["creativeCatalog"] == failed["creativeCatalog"]
            result = _wait_state(client, identifier, "PLAN_VALIDATED")
            assert result["planVersion"] == 1
        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            rows = connection.execute(
                """SELECT document, value FROM production.creative_work_units
                                         WHERE production_id = %s""",
                (identifier,),
            ).fetchall()
            reservations = connection.execute(
                """SELECT count(*) FROM intelligence.budget_reservations
                                                 WHERE production_id = %s""",
                (identifier,),
            ).fetchone()
        units = [CreativeWorkUnit.model_validate(row[0]) for row in rows]
        assert sorted(unit.stage for unit in units if unit.state == "VALIDATED") == [
            f"T{i:02}" for i in range(9)
        ]
        assert len(units) == 10
        checkpoints = {
            unit.stage: value
            for unit, (_, value) in zip(units, rows, strict=True)
            if unit.state == "VALIDATED"
        }
        narrative_plan = NarrativePlan.model_validate(checkpoints["T01"])
        assert checkpoints["T00"]["brief"]["narrativeProfile"] == expected_profile
        assert narrative_plan.plan.narrative_layout is not None
        assert checkpoints["T02"]["narrativeRevision"] == narrative_plan.revision
        timeline = NarrationTimeline.model_validate(checkpoints["T03"])
        assert timeline.duration_us == 60_000_000 and timeline.alignment is None
        for unit in (
            item for item in units if item.provenance == "SIMULATED" and item.state == "VALIDATED"
        ):
            assert unit.model == "cp-01-simulated" and unit.skills and unit.usage is not None
            assert unit.usage.creative_calls == 1 and unit.usage.input_tokens is None
            assert unit.batches and unit.batches[0].id == f"{unit.id}:batch-1"
        assert reservations == (0,)
        assert client.delete(f"/api/v1/projects/{item['projectId']}").status_code == 204
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            remaining = connection.execute(
                "SELECT count(*) FROM production.creative_work_units WHERE production_id = %s",
                (identifier,),
            ).fetchone()
        assert remaining == (0,)


@pytest.mark.parametrize("controlled", [False, True], ids=["ordinary", "controlled"])
def test_literal_contradiction_persists_before_composition(
    tmp_path: Path, controlled: bool
) -> None:
    config = replace(_configuration(tmp_path), controlled_creative_pipeline=controlled)
    statement = "El total fue 12."
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        item = _create(
            client,
            "ASSISTED",
            narrative_provider="CODEX_SDK",
            script=statement,
            datasets=[
                {
                    "schemaVersion": "1.0.0",
                    "id": "counts",
                    "title": "Entregas",
                    "columns": [{"key": "total", "label": "Total", "kind": "number"}],
                    "rows": [{"total": 10}],
                }
            ],
            narrativeProfile={
                "claims": [
                    {"key": "c1", "statement": statement, "kind": "FACT", "evidenceIds": ["e1"]}
                ],
                "authorizedEvidence": [
                    {
                        "id": "e1",
                        "statement": statement,
                        "source": "DATASET",
                        "datasetId": "counts",
                        "cell": {"row": 0, "column": "total"},
                        "expected": 12,
                    }
                ],
            },
        )
        identifier = str(item["id"])
        with _workers(client, config, {"creative.compose": None, "creative.narrative": None}):
            assert _action(client, item, "generate").status_code == 202
            _wait_state(client, identifier, "NEEDS_REPAIR")
        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            rows = connection.execute(
                """SELECT document, value FROM production.creative_work_units
                   WHERE production_id = %s ORDER BY document->>'stage'""",
                (identifier,),
            ).fetchall()
            queued = connection.execute(
                "SELECT count(*) FROM production.jobs WHERE production_id = %s",
                (identifier,),
            ).fetchone()
        assert [row[0]["stage"] for row in rows] == ["T00", "T01"]
        assert rows[1][0]["state"] == "FAILED"
        result = NarrativePlan.model_validate(rows[1][1])
        assert result.status == "BLOCKED_REVIEW" and result.editorial_script == statement
        assert result.claims[0].status == "CONTRADICTED"
        assert queued == (0,)
        assert client.delete(f"/api/v1/projects/{item['projectId']}").status_code == 204


def test_ordinary_assisted_waits_for_measured_voice_before_composition(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    voice = "es_MX-ald-medium"
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        item = _create(
            client,
            "ASSISTED",
            narrative_provider="CODEX_SDK",
            script="Probamos el flujo de voz.",
            audioMode="generated",
            voiceProfileId=voice,
        )
        assert item["workflowVersion"] == "1.3.0"
        with _workers(
            client,
            config,
            {"creative.compose": None, "audio.generate": None, "audio.align": None},
            voices=(voice,),
        ):
            assert _action(client, item, "generate").status_code == 202
            _wait_state(client, str(item["id"]), "AUDIO_ALIGNING")
        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            queued = connection.execute(
                "SELECT kind FROM production.jobs WHERE production_id = %s", (item["id"],)
            ).fetchall()
            stages = connection.execute(
                "SELECT document->>'stage' FROM production.creative_work_units WHERE production_id = %s ORDER BY 1",
                (item["id"],),
            ).fetchall()
        assert queued == [("audio.align",)]
        assert stages == [("T00",), ("T01",), ("T02",)]


def _finish_cinematic_fixture(
    client: TestClient,
    config: ApiConfig,
    identifier: str,
    directory: Path,
    dsn: object,
    *,
    render: bool = True,
) -> None:
    def artifact(kind: str) -> tuple[str, Path]:
        with psycopg.connect(str(dsn)) as connection:
            row = connection.execute(
                "SELECT id, uri FROM media.artifacts WHERE production_id = %s AND kind = %s",
                (identifier, kind),
            ).fetchone()
        assert row is not None
        return str(row[0]), config.storage_root / str(row[1])

    _, compiled = artifact("compiled")
    dsl = CompiledVideoDSL.model_validate_json(compiled.read_bytes())
    browser = os.environ.get(
        "APVE_E2E_BROWSER", "C:/Program Files/Google/Chrome/Application/chrome.exe"
    )
    for kind, state, checking, scale in (
        ("preview", "PREVIEW_RENDERING", "QUALITY_CHECKING", "0.5"),
        ("final", "RENDERING", "FINAL_VALIDATING", "1"),
    ):
        pending = _wait_state(client, identifier, state)
        path = (
            directory / f"{kind}.mp4"
            if render
            else Path(__file__).resolve().parents[1]
            / "docs"
            / "audits"
            / "cp-04"
            / "evidence"
            / f"{kind}.mp4"
        )
        worker = _FRONTEND.parent / "backend" / "workers" / "rendering"
        if render:
            result = subprocess.run(
                [
                    "node",
                    "--import",
                    "tsx",
                    "src/cli.ts",
                    "render",
                    str(compiled),
                    str(path),
                    "--scale",
                    scale,
                    "--browser",
                    browser,
                    "--concurrency",
                    "1",
                    "--cache",
                    str(config.storage_root / "cp04-render-cache"),
                ],
                cwd=worker,
                capture_output=True,
                encoding="utf-8",
                check=False,
                timeout=125,
            )
            assert result.returncode == 0, result.stderr
        _deliver_plan(client, config, pending, filename=f"{kind}.mp4", media=path)
        validating = _wait_state(client, identifier, checking)
        artifact_id, path = artifact(kind)
        report = asyncio.run(validate_video(path, artifact_id, dsl, final=kind == "final"))
        assert report.status == "passed", report.wire()
        _deliver_plan(client, config, validating, report.wire(), filename="quality.json")
        (directory / f"quality-{kind}.json").write_text(
            json.dumps(report.wire(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    _wait_state(client, identifier, "COMPLETED")


def test_cp06_extracts_and_reuses_only_reviewed_project_knowledge(tmp_path: Path) -> None:
    config = replace(_configuration(tmp_path), controlled_creative_pipeline=True)
    dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
    evidence = os.getenv("APVE_CP06_EVIDENCE")
    render = bool(evidence) and os.getenv("APVE_CP06_RENDER", "1") == "1"
    directory = Path(evidence).resolve() if evidence else tmp_path / "knowledge-evidence"
    directory.mkdir(parents=True, exist_ok=True)
    checks = {"creative.compose": None, **_RENDER_CHECKS}
    app = create_app(config)
    unfiltered: tuple[str, ...] = ()
    with TestClient(app, backend_options={"loop_factory": asyncio.SelectorEventLoop}) as client:
        assert client.portal is not None
        runtime = cast(api_module.Services, app.state.services)
        registry = KnowledgeStore(runtime.engine)
        with _workers(client, config, checks):
            original = _create(
                client,
                "ASSISTED",
                narrative_provider="CODEX_SDK",
                script="  La prueba conserva este guion. ",
                targetDurationSeconds=2,
            )
            source_id, project = str(original["id"]), str(original["projectId"])
            with pytest.raises(Conflict, match="completada"):
                client.portal.call(runtime.productions.knowledge_source, project, source_id)
            generated = _action(client, original, "generate")
            assert generated.status_code == 202, generated.json()
            _deliver_plan(
                client,
                config,
                _wait_state(client, source_id, "PLANNING"),
                cinematic=True,
                damage_sync=True,
            )
            blocked = _wait_state(client, source_id, "NEEDS_REPAIR")
            with pytest.raises(Conflict, match="completada"):
                client.portal.call(runtime.productions.knowledge_source, project, source_id)
            assert _action(client, blocked, "generate", retry=True).status_code == 202
            _deliver_plan(
                client, config, _wait_state(client, source_id, "PLANNING"), cinematic=True
            )
            assert (
                _action(
                    client, _wait_state(client, source_id, "PLAN_VALIDATED"), "approve"
                ).status_code
                == 202
            )
            _deliver_plan(
                client, config, _wait_state(client, source_id, "COMPILING"), cinematic=True
            )
            _wait_state(client, source_id, "PREVIEW_RENDERING")
            _finish_cinematic_fixture(
                client,
                config,
                source_id,
                directory,
                dsn.render_as_string(hide_password=False),
                render=render,
            )

        source, assembly, snapshot = client.portal.call(
            runtime.productions.knowledge_source, project, source_id
        )
        resources = client.portal.call(registry.snapshot_resources, snapshot.resources)
        candidates = extract_patterns(project, source, assembly, resources, "APVE-ORIGINAL")
        entries = client.portal.call(registry.add_candidates, candidates)
        assert entries == client.portal.call(registry.add_candidates, candidates)
        assert entries and all(row.status == "CANDIDATE" for row in entries)
        assert "Control de entrega" not in json.dumps([row.fragment.wire() for row in entries])
        recipe = next(row for row in entries if row.fragment.category == "SCENE_RECIPE")
        shot = next(row for row in entries if row.fragment.category == "SHOT")
        narrative = next(row for row in entries if row.fragment.category == "NARRATIVE_RECIPE")

        async def review(id_: str, status: KnowledgeStatus) -> CreativeKnowledge:
            return await registry.review(
                project,
                id_,
                1,
                status,
                actor="cp06-fixture-reviewer",
                reason="Revisión de datos sintéticos",
            )

        target_id = str(uuid4())
        assert not client.portal.call(registry.retrieve, project, target_id, "T06", unfiltered)
        with pytest.raises(RegistryError, match="Transición"):
            client.portal.call(review, recipe.id, "APPROVED")
        client.portal.call(review, narrative.id, "REJECTED")
        assert not client.portal.call(registry.retrieve, project, target_id, "T01", ["divulgacion"])
        client.portal.call(review, shot.id, "VALIDATED")
        client.portal.call(review, shot.id, "APPROVED")
        client.portal.call(review, shot.id, "DEPRECATED")
        client.portal.call(review, recipe.id, "VALIDATED")
        assert not client.portal.call(registry.retrieve, project, target_id, "T06", unfiltered)
        client.portal.call(review, recipe.id, "APPROVED")
        available = client.portal.call(
            registry.retrieve, project, target_id, "T06", ["divulgacion"]
        )
        assert (
            len(available) == 1
            and available[0].id == recipe.id
            and available[0].source_production_id == source_id
        )
        assert not client.portal.call(
            registry.retrieve, project, target_id, "T06", ["programacion"]
        )
        assert not client.portal.call(registry.retrieve, str(uuid4()), target_id, "T06", unfiltered)
        assert not client.portal.call(registry.retrieve, project, source_id, "T06", unfiltered)

        dep = recipe.dependencies[0].resource

        def set_resource_status(status: str) -> None:
            with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
                connection.execute(
                    "UPDATE registry.resource_versions SET status = %s WHERE resource_id = %s AND version = %s",
                    (status, dep.component_id, dep.version),
                )

        set_resource_status("DEPRECATED")
        try:
            assert not client.portal.call(registry.retrieve, project, target_id, "T06", unfiltered)
        finally:
            set_resource_status("APPROVED")

        def next_production() -> tuple[CreativeWorkUnit, CreativeAssembly, bool]:
            item = _create(
                client,
                "ASSISTED",
                project_id=project,
                narrative_provider="CODEX_SDK",
                script="Un guion nuevo para otro video.",
                topic="Una producción diferente",
                targetDurationSeconds=2,
            )
            identifier = str(item["id"])
            with _workers(client, config, checks):
                generated = _action(client, item, "generate")
                assert generated.status_code == 202, generated.json()
                inputs = _deliver_plan(
                    client, config, _wait_state(client, identifier, "PLANNING"), cinematic=True
                )
                assert inputs is not None
                _wait_state(client, identifier, "PLAN_VALIDATED")
            with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
                rows = connection.execute(
                    "SELECT document, value FROM production.creative_work_units WHERE production_id = %s AND document->>'stage' IN ('T06','T08') ORDER BY document->>'stage'",
                    (identifier,),
                ).fetchall()
                reservations = connection.execute(
                    "SELECT count(*) FROM intelligence.budget_reservations WHERE production_id = %s",
                    (identifier,),
                ).fetchone()
            assert len(rows) == 2 and reservations == (0,)
            return (
                CreativeWorkUnit.model_validate(rows[0][0]),
                CreativeAssembly.model_validate(rows[1][1]),
                "creativeKnowledge" in inputs,
            )

        reused, target, included = next_production()
        assert included and reused.usage and reused.usage.creative_calls == 1
        assert reused.knowledge and reused.knowledge[0].reason == "LOCAL_RECIPE"
        assert reused.knowledge[0].id == recipe.id and reused.knowledge[0].version == recipe.version
        assert target.plan and target.plan.cinematic
        assert target.plan.cinematic.assignments[0].strategy == "A"
        title_layer = target.plan.cinematic.shots[0].layers[0]
        assert title_layer.props["text"] == "Una producción diferente"
        client.portal.call(review, recipe.id, "REVOKED")
        assert not client.portal.call(registry.retrieve, project, target_id, "T06", unfiltered)
        fallback, fallback_assembly, included = next_production()
        assert not included and fallback.usage and fallback.usage.creative_calls == 2
        assert (
            not fallback.knowledge and fallback_assembly.plan and fallback_assembly.plan.cinematic
        )
        assert fallback_assembly.plan.cinematic.assignments[0].strategy == "B"
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            history = connection.execute(
                "SELECT actor, status, reason, created_at FROM registry.knowledge_reviews WHERE id = %s AND version = 1 ORDER BY sequence",
                (recipe.id,),
            ).fetchall()
        assert [row[1] for row in history] == ["VALIDATED", "APPROVED", "REVOKED"]
        if evidence:
            (directory / "reuse.json").write_text(
                json.dumps(
                    {
                        "scope": "controlled-fixture",
                        "sourceMedia": "rendered-locally" if render else "cp04-fixture-media",
                        "candidates": [row.wire() for row in entries],
                        "reused": reused.wire(),
                        "fallback": fallback.wire(),
                        "materialization": {
                            "resource": title_layer.resource.wire(),
                            "text": title_layer.props["text"],
                            "strategy": target.plan.cinematic.assignments[0].strategy,
                        },
                        "approvalHistory": [
                            {
                                "actor": row[0],
                                "status": row[1],
                                "reason": row[2],
                                "createdAt": row[3].isoformat(),
                            }
                            for row in history
                        ],
                        "exclusions": [
                            "failed-synchronization",
                            "CANDIDATE",
                            "VALIDATED",
                            "REJECTED",
                            "DEPRECATED",
                            "REVOKED",
                            "resource-deprecated",
                            "other-project",
                            "other-typology",
                            "same-production",
                        ],
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )


def test_controlled_cinematic_plan_recovers_only_synchronization_after_restart(
    tmp_path: Path,
) -> None:
    config = replace(_configuration(tmp_path), controlled_creative_pipeline=True)
    dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
    evidence = os.getenv("APVE_CP04_EVIDENCE")
    directory = Path(evidence).resolve() if evidence else None
    checks = {"creative.compose": None, **_RENDER_CHECKS}
    script = "  La prueba conserva este guion. "
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        item = _create(
            client,
            "ASSISTED",
            narrative_provider="CODEX_SDK",
            script=script,
            targetDurationSeconds=2,
        )
        identifier = str(item["id"])
        with _workers(client, config, checks):
            assert _action(client, item, "generate").status_code == 202
            pending = _wait_state(client, identifier, "PLANNING")
            first = _deliver_plan(client, config, pending, cinematic=True, damage_sync=True)
            assert first and first["jobKind"] == "creative.compose"
            _wait_state(client, identifier, "NEEDS_REPAIR")

    def observed() -> tuple[list[CreativeWorkUnit], CreativeAssembly]:
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            rows = connection.execute(
                """SELECT document, value FROM production.creative_work_units
                   WHERE production_id = %s ORDER BY document->>'stage', revision""",
                (identifier,),
            ).fetchall()
        return (
            [CreativeWorkUnit.model_validate(row[0]) for row in rows],
            CreativeAssembly.model_validate(rows[-1][1]),
        )

    before, blocked = observed()
    assert blocked.plan is None and {item.stage for item in blocked.validation.diagnostics} == {
        "T07"
    }
    assert {item.action for item in blocked.validation.diagnostics} == {"RESYNCHRONIZE"}
    assert not any("T01" in item.affected_stages for item in blocked.validation.diagnostics)
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        with _workers(client, config, checks):
            pending = _wait_state(client, identifier, "NEEDS_REPAIR")
            assert _action(client, pending, "generate", retry=True).status_code == 202
            resumed = _deliver_plan(
                client, config, _wait_state(client, identifier, "PLANNING"), cinematic=True
            )
            assert resumed is not None
            unit = CreativeWorkUnit.model_validate(resumed["creativeWorkUnit"])
            assert unit.stage == "T07" and unit.provider == "LOCAL" and unit.budget.max_calls == 0
            approved = _wait_state(client, identifier, "PLAN_VALIDATED")
            assert _action(client, approved, "approve").status_code == 202
            compiling = _wait_state(client, identifier, "COMPILING")
            _deliver_plan(client, config, compiling, cinematic=True)
            _wait_state(client, identifier, "PREVIEW_RENDERING")
            if directory:
                directory.mkdir(parents=True, exist_ok=True)
                _finish_cinematic_fixture(
                    client,
                    config,
                    identifier,
                    directory,
                    dsn.render_as_string(hide_password=False),
                )
        after, validated = observed()
        assert [unit.wire() for unit in before if unit.stage < "T07"] == [
            unit.wire() for unit in after if unit.stage < "T07"
        ]
        assert sum(unit.stage == "T07" for unit in after) == 2
        assert sum(unit.stage == "T08" for unit in after) == 2
        assert all(
            unit.provider == "LOCAL" and unit.budget.max_calls == 0 and unit.usage is None
            for unit in after
            if unit.stage == "T08"
        )
        assert validated.plan and validated.plan.cinematic
        assert "".join(scene.narration or "" for scene in validated.plan.scenes) == script
        assert validated.coverage.covered == validated.coverage.required == 1
        assert validated.validation.diagnostics == []
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            brain = connection.execute(
                """SELECT markdown, execution, content_hash FROM production.creative_brains
                   WHERE production_id = %s ORDER BY revision DESC LIMIT 1""",
                (identifier,),
            ).fetchone()
            compiled = connection.execute(
                """SELECT uri FROM media.artifacts WHERE production_id = %s AND kind = 'compiled'""",
                (identifier,),
            ).fetchone()
            reserved = connection.execute(
                "SELECT count(*) FROM intelligence.budget_reservations WHERE production_id = %s",
                (identifier,),
            ).fetchone()
        assert brain and compiled and "COMPILING" in brain[1]
        assert hashlib.sha256(brain[0].encode()).hexdigest() == brain[2]
        assert validated.manifest.content_hash in brain[0] and reserved == (0,)
        if directory:
            with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
                checkpoint_values = connection.execute(
                    """SELECT DISTINCT ON (document->>'stage') document, value
                       FROM production.creative_work_units WHERE production_id = %s
                       ORDER BY document->>'stage', revision DESC""",
                    (identifier,),
                ).fetchall()
            for name, value in (
                ("creative-plan.json", validated.plan.wire()),
                ("manifest.json", validated.manifest.wire()),
                ("coverage.json", validated.coverage.wire()),
                ("validation.json", validated.validation.wire()),
                (
                    "assembly-inputs.json",
                    {
                        document["stage"]: {"unit": document, "value": value}
                        for document, value in checkpoint_values
                        if document["stage"] != "T08"
                    },
                ),
                (
                    "recovery.json",
                    {
                        "failure": blocked.validation.wire(),
                        "before": [unit.wire() for unit in before],
                        "after": [unit.wire() for unit in after],
                        "reservedProviderCalls": 0,
                    },
                ),
            ):
                (directory / name).write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            (directory / "CREATIVE_BRAIN.md").write_text(brain[0], encoding="utf-8")
            (directory / "compiled.json").write_bytes(
                (config.storage_root / compiled[0]).read_bytes()
            )
        else:
            assert client.post(f"/api/v1/productions/{identifier}/cancel").status_code == 200
        assert client.delete(f"/api/v1/projects/{item['projectId']}").status_code == 204


def test_chatgpt_narrative_passes_to_codex_composition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class AuthorizedChatGPT:
        async def status(self) -> ChatGPTStatus:
            return ChatGPTStatus(
                configured=True,
                enabled=True,
                authorization="authorized",
                account="test@example.test",
                models=[
                    ChatGPTModel(
                        slug="fake-narrator", display_name="Narrador", reasoning_efforts=["high"]
                    )
                ],
            )

        async def readiness(self, choice: ChatGPTNarrativeSettings | None) -> ReadinessIssue | None:
            return (
                None
                if choice is not None
                else ReadinessIssue(
                    category="validation",
                    code="CHATGPT_MODEL_REQUIRED",
                    message="Selecciona un modelo.",
                )
            )

        async def access(self, choice: ChatGPTNarrativeSettings | None) -> ChatGPTAccess:
            assert choice is not None
            return ChatGPTAccess("fake-credential", choice.model, choice.reasoning_effort)

    def session_factory(*_: object) -> AuthorizedChatGPT:
        return AuthorizedChatGPT()

    monkeypatch.setattr(api_module, "ChatGPTSession", session_factory)
    config = replace(_configuration(tmp_path), chatgpt_directory=tmp_path / "private")
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        assert client.get("/api/v1/creative/providers").json()["chatGPT"]["enabled"]
        item = _create(
            client,
            "ASSISTED",
            narrative_provider="CHATGPT",
            script="El medidor cambia.\nComparamos el resultado.",
            narrativeDescription="Incluye una pausa.",
        )
        checks: dict[str, str | None] = {
            "creative.compose": None,
            "creative.narrative": "CODEX_AUTH_REQUIRED",
        }
        choice: dict[str, object] = {"model": "fake-narrator", "reasoningEffort": "high"}
        with _workers(client, config, checks):
            blocked = _action(client, item, "generate", chatgpt_narrative=choice)
            assert blocked.status_code == 503
            assert "CHATGPT_WORKER_UPDATE_REQUIRED" in {
                issue["code"] for issue in blocked.json()["issues"]
            }
        models: tuple[dict[str, object], ...] = (
            {"slug": "codex-sol", "displayName": "Codex Sol", "reasoningEfforts": ["high"]},
        )
        with _workers(client, config, checks, chatgpt=True, codex_models=models):
            assert client.get("/api/v1/creative/providers").json()["codex"]["models"] == list(
                models
            )
            no_model = _action(client, item, "generate")
            assert (
                no_model.status_code == 422
                and no_model.json()["issues"][0]["code"] == "CHATGPT_MODEL_REQUIRED"
            )
            invalid = _action(
                client,
                item,
                "generate",
                chatgpt_narrative=choice,
                codex_selection={"model": "codex-sol", "reasoningEffort": "low"},
            )
            assert invalid.status_code == 422
            assert invalid.json()["issues"][0]["code"] == "CODEX_REASONING_UNSUPPORTED"
            codex: dict[str, object] = {"model": "codex-sol", "reasoningEffort": "high"}
            assert (
                _action(
                    client, item, "generate", chatgpt_narrative=choice, codex_selection=codex
                ).status_code
                == 202
            )
            identifier = str(item["id"])
            planning = _wait_state(client, identifier, "PLANNING")
            narrative_job = _active_job(config.database_url, identifier)[0]
            inputs = _deliver_plan(
                client,
                config,
                planning,
                _NARRATIVE,
                filename="narrative.json",
                inspect_input=True,
                chatgpt_access=200,
            )
            assert inputs is not None and inputs["jobKind"] == "creative.narrative"
            assert "creativeCatalog" not in inputs
            for _ in range(50):
                if _active_job(config.database_url, identifier)[0] != narrative_job:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("El trabajo de composición no se programó")
            final_inputs = _deliver_plan(
                client,
                config,
                _wait_state(client, identifier, "PLANNING"),
                _COMPOSITION,
                inspect_input=True,
                chatgpt_access=409,
            )
            assert final_inputs is not None and final_inputs["jobKind"] == "creative.compose"
            assert "narrativePlan" in final_inputs
            brief = cast(dict[str, object], final_inputs["brief"])
            settings = cast(dict[str, object], brief["creativeSettings"])
            assert settings["audiovisualProvider"] == "CODEX_SDK"
            assert settings["chatgptNarrative"] == choice
            assert settings["codexSelection"] == codex
            final = _wait_state(client, identifier, "PLAN_VALIDATED")
            assert _action(client, final, "render").status_code == 409


def test_definitive_script_does_not_require_a_narrative_consumer(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with (
        TestClient(
            create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
        ) as client,
        _workers(client, config, {"creative.compose": None}),
    ):
        item = _create(
            client, "ASSISTED", narrative_provider="CODEX_SDK", script="Este texto se conserva."
        )
        started = _action(client, item, "generate")
        assert started.status_code == 202
        composition = _PLAN | {
            "scenes": [
                {
                    "id": "scene-1",
                    "strategy": "composition",
                    "narrativePurpose": "Prueba",
                    "targetDurationSeconds": 60,
                    "layers": [
                        {
                            "componentId": "typography.animated-title",
                            "version": "1.0.0",
                            "props": {"text": "Prueba"},
                        }
                    ],
                }
            ],
        }
        observed = _deliver_plan(
            client, config, cast(dict[str, object], started.json()), composition, inspect_input=True
        )
        assert observed and observed["jobKind"] == "creative.compose"
        assert _wait_state(client, str(item["id"]), "PLAN_VALIDATED")["planVersion"] == 1


def _start_creative_production(client: TestClient) -> str:
    project = client.post("/api/v1/projects", json={"name": "Production reliability integration"})
    project.raise_for_status()
    creation = client.post(
        "/api/v1/productions",
        json={
            "projectId": project.json()["id"],
            "brief": {
                "schemaVersion": "1.0.0",
                "topic": "Control de entrega",
                "objective": "Verificar la ejecución de ordenes",
                "audience": "Equipo APVE",
                "language": "es",
                "targetDurationSeconds": 60,
                "mode": "ASSISTED",
                "audioMode": "none",
            },
        },
    )
    creation.raise_for_status()
    item = cast(dict[str, object], creation.json())
    assert _action(client, item, "generate").status_code == 202
    return str(item["id"])


def test_cancelled_lease_and_duplicate_result_preserve_state(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with (
        TestClient(
            create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
        ) as client,
        _workers(client, config, {"creative.plan": None}),
    ):
        assert client.get("/health/ready").status_code == 200
        production = _start_creative_production(client)
        job, attempt, correlation = _active_job(config.database_url, production)
        endpoint = f"/internal/v1/jobs/{job}"
        headers = {"Authorization": f"Bearer {config.token}"}
        lease_request = {"workerId": "integration-test", "attempt": attempt}
        assert client.post(f"{endpoint}/lease", json=lease_request).status_code == 401
        leased = client.post(f"{endpoint}/lease", json=lease_request, headers=headers)
        leased.raise_for_status()
        assert (
            client.post(f"{endpoint}/lease", json=lease_request, headers=headers).status_code == 409
        )
        token = int(leased.json()["fencingToken"])

        def envelope(job_id: str, fence: int, origin: str, execution: int) -> MessageEnvelope:
            return MessageEnvelope.model_validate(
                {
                    "message_id": str(uuid4()),
                    "message_type": "production.job-result",
                    "schema_version": "1.0.0",
                    "correlation_id": origin,
                    "causation_id": None,
                    "production_id": production,
                    "job_id": job_id,
                    "plan_version": 0,
                    "execution_version": execution,
                    "idempotency_key": f"{job_id}:{fence}",
                    "attempt": 1,
                    "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "payload": {
                        "schemaVersion": "1.0.0",
                        "jobId": job_id,
                        "productionId": production,
                        "planVersion": 0,
                        "executionVersion": execution,
                        "status": "WAITING_FOR_AUTH",
                        "artifacts": [],
                        "fencingToken": fence,
                    },
                }
            )

        first_result = envelope(job, token, correlation, 1)
        asyncio.run(_publish(config.rabbitmq_url, first_result))
        blocked = _wait_state(client, production, "WAITING_FOR_AUTH")
        assert blocked["version"] == 3
        assert _action(client, blocked, "generate", retry=True).status_code == 202
        next_job, attempt, next_correlation = _active_job(config.database_url, production)
        assert next_job != job
        lease_url = f"/internal/v1/jobs/{next_job}/lease"
        next_lease = client.post(
            lease_url, json={"workerId": "integration-test", "attempt": attempt}, headers=headers
        )
        next_lease.raise_for_status()
        new_token = int(next_lease.json()["fencingToken"])
        assert client.post(f"/api/v1/productions/{production}/cancel").status_code == 200
        heartbeat_url = f"/internal/v1/jobs/{next_job}/heartbeat"
        assert (
            client.post(
                heartbeat_url, json={"fencingToken": new_token}, headers=headers
            ).status_code
            == 409
        )
        asyncio.run(
            _publish(config.rabbitmq_url, envelope(next_job, new_token, next_correlation, 2))
        )
        assert _wait_state(client, production, "CANCELLED")["version"] == 5

        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            rows = connection.execute(
                "SELECT idempotency_key FROM production.inbox_messages "
                "WHERE idempotency_key IN (%s, %s)",
                (f"{job}:{token}", f"{next_job}:{new_token}"),
            ).fetchall()
        assert rows == [(f"{job}:{token}",)]


def test_expired_creative_lease_requires_explicit_retry(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with (
        TestClient(
            create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
        ) as client,
        _workers(client, config, {"creative.plan": None}),
    ):
        production = _start_creative_production(client)
        job, attempt, _ = _active_job(config.database_url, production)
        headers = {"Authorization": f"Bearer {config.token}"}
        lease = client.post(
            f"/internal/v1/jobs/{job}/lease",
            json={"workerId": "integration-test", "attempt": attempt},
            headers=headers,
        )
        lease.raise_for_status()
        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            cursor = connection.execute(
                "UPDATE production.jobs SET lease_until = now() - interval '1 second' "
                "WHERE id = %s AND production_id = %s AND status = 'LEASED'",
                (job, production),
            )
            assert cursor.rowcount == 1
        blocked = _wait_state(client, production, "NEEDS_REPAIR")
        assert blocked["executionVersion"] == 1
        assert _active_job(config.database_url, production)[0] == job
        assert _action(client, blocked, "generate", retry=True).status_code == 202
        assert _wait_state(client, production, "PLANNING")["executionVersion"] == 2
        assert _active_job(config.database_url, production)[0] != job
        assert client.post(f"/api/v1/productions/{production}/cancel").status_code == 200


def test_effective_routes_and_operational_diagnostics(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        manual = _create(client, "MANUAL", plan=True)
        assert client.post(f"/api/v1/productions/{manual['id']}/start").status_code == 409
        blocked = _action(client, manual, "render")
        assert blocked.status_code == 503
        assert {"code": "CONSUMER_MISSING", "category": "execution"} in [
            {"code": issue["code"], "category": issue["category"]}
            for issue in blocked.json()["issues"]
        ] or any(issue["code"] == "QUEUE_MISSING" for issue in blocked.json()["issues"])
        assert (
            client.get(f"/api/v1/productions/{manual['id']}").json()["version"] == manual["version"]
        )
        assert (
            client.put(
                "/internal/v1/workers/availability",
                json={"workerId": f"test-{uuid4()}", "checks": {"creative.plan": None}},
            ).status_code
            == 401
        )
        with (
            _workers(client, config, _RENDER_CHECKS) as broker,
            _workers(client, config, {"creative.plan": "CODEX_AUTH_REQUIRED"}),
        ):
            assert client.portal is not None

            async def unbind() -> None:
                queue = await broker.channel.get_queue("apve.render.preview", ensure=False)
                await queue.unbind(broker.commands, "render.preview.v1")

            client.portal.call(unbind)
            missing_binding = _action(client, manual, "render")
            assert missing_binding.status_code == 503
            assert missing_binding.json()["issues"][0]["code"] == "BINDING_MISSING"

            async def bind() -> None:
                queue = await broker.channel.get_queue("apve.render.preview", ensure=False)
                await queue.bind(broker.commands, "render.preview.v1")

            client.portal.call(bind)
            assert _action(client, manual, "render").json()["state"] == "COMPILING"
            template = _create(
                client,
                "TEMPLATE",
                template={"componentId": "template.data-story", "version": "3.0.0"},
                templateParameters={"labelColumn": "mes", "valueColumn": "energia"},
                datasets=[
                    import_dataset(
                        b"Mes,Energia [kWh]\nEne,35\nFeb,29\n",
                        "uso.csv",
                        "Uso de prueba",
                        "Medidor",
                    ).wire()
                ],
            )
            assert template["state"] == "PLAN_VALIDATED"
            started = _action(client, template, "render")
            assert started.status_code == 202 and started.json()["brief"]["mode"] == "TEMPLATE"
            reused = _create(client, "ASSISTED", plan=True, executionPolicy="CONTINUOUS")
            started = _action(client, reused, "render")
            assert started.status_code == 202 and started.json()["brief"]["mode"] == "ASSISTED"
            assert (
                client.get(f"/api/v1/productions/{reused['id']}/plans").json()[0]["origin"]
                == "reused"
            )
            assisted = _action(client, _create(client, "ASSISTED"), "generate")
            assert assisted.status_code == 503
            assert assisted.json()["issues"][0]["code"] == "CODEX_AUTH_REQUIRED"


def test_template_materialization_uses_immutable_project_revisions_without_workers(
    tmp_path: Path,
) -> None:
    config = _configuration(tmp_path)
    with TestClient(
        create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:
        project = client.post("/api/v1/projects", json={"name": "Parametrización versionada"})
        project.raise_for_status()
        project_id = str(project.json()["id"])
        blueprint: dict[str, object] = {
            "schemaVersion": "1.0.0",
            "title": "Título de una producción anterior",
            "narrative": "Archivo",
            "scenes": [
                {
                    "id": "apertura",
                    "targetDurationSeconds": 25,
                    "strategy": "composition",
                    "narration": "No reutilizar esta narración",
                    "narrativePurpose": "Contenido de ejemplo",
                    "template": {"componentId": "template.technology", "version": "2.0.0"},
                    "layers": [
                        {
                            "componentId": "typography.animated-title",
                            "version": "1.0.0",
                            "props": {"text": "Campaña anterior", "align": "center"},
                        }
                    ],
                }
            ],
        }
        created = client.post(
            f"/api/v1/projects/{project_id}/templates",
            json={"name": "Apertura propia", "plan": blueprint},
        )
        created.raise_for_status()
        template_id = str(created.json()["id"])
        assert created.json()["profile"]["acceptedInputs"] == ["literal", "script-segments"]
        template_path = f"/api/v1/projects/{project_id}/templates/{template_id}"
        scene = CreativePlan.model_validate(blueprint).scenes[0]
        modified = scene.wire() | {
            "layers": [
                layer.wire() | {"props": {"text": "Otro ejemplo", "align": "left"}}
                for layer in scene.layers
            ]
        }
        edited = client.put(
            template_path,
            json={
                "name": "Apertura editada",
                "expectedRevision": 1,
                "plan": {**blueprint, "scenes": [modified]},
            },
        )
        edited.raise_for_status()
        brief: dict[str, object] = {
            "schemaVersion": "1.0.0",
            "topic": "Nuevo título",
            "objective": "Nueva producción",
            "audience": "Operadores",
            "language": "es",
            "targetDurationSeconds": 24.5,
            "mode": "TEMPLATE",
            "audioMode": "none",
            "templateParameters": {},
        }
        path = "/api/v1/productions"
        for revision, align in ((1, "center"), (2, "left")):
            reference = {"componentId": template_id, "version": f"{revision}.0.0"}
            payload = {"projectId": project_id, "brief": {**brief, "template": reference}}
            result = client.post(path, json=payload)
            result.raise_for_status()
            item = result.json()
            assert (
                item["planVersion"] == 1
                and item["state"] == "PLAN_VALIDATED"
                and item["brief"]["mode"] == "TEMPLATE"
            )
            stored = client.get(f"{path}/{item['id']}/plans").json()[0]
            scene = stored["plan"]["scenes"][0]
            assert stored["origin"] == "template" and scene["template"] == reference
            assert scene["layers"][0]["props"] == {"text": "Nuevo título", "align": align}
            assert scene["targetDurationSeconds"] == 24.5 and "narration" not in scene
            assert (
                client.post(path, json={**payload, "plan": blueprint}).json()["issues"][0]["code"]
                == "TEMPLATE_PLAN_SUPPLIED"
            )
        assert client.get(f"{template_path}?revision=1").json()["plan"] == blueprint
        rejected = client.post(
            path,
            json={
                "projectId": project_id,
                "brief": {
                    **brief,
                    "template": {"componentId": "template.data-story", "version": "2.0.0"},
                },
            },
        )
        assert (
            rejected.status_code == 422
            and rejected.json()["issues"][0]["code"] == "TEMPLATE_INVALID"
        )


def test_current_plan_approval_and_continuous_handoff(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with (
        TestClient(
            create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
        ) as client,
        _workers(client, config, {"creative.plan": None}),
    ):
        script = " Abrimos la explicación.\r\nCerramos con el resultado. "
        review = _create(
            client,
            "ASSISTED",
            audioMode="generated",
            voiceProfileId="es_MX-ald-medium",
            script=script,
            creativePrompt="Explica el resultado.",
            narrativeDescription="Primero el medidor y luego la comparación.",
        )
        identifier = str(review["id"])
        reviewed_path = f"/api/v1/productions/{identifier}"
        assert _action(client, review, "generate").status_code == 202
        planning = _wait_state(client, identifier, "PLANNING")
        creative_job = _active_job(config.database_url, identifier)[0]
        opening = CreativePlan.model_validate(_PLAN).scenes[0].wire()
        candidate = _PLAN | {
            "scenes": [
                opening,
                opening | {"id": "silencio", "intent": {"silent": True}},
                opening | {"id": "cierre"},
            ]
        }
        _deliver_plan(client, config, planning, candidate)
        first = _wait_state(client, identifier, "PLAN_VALIDATED")
        assert _active_job(config.database_url, identifier)[0] == creative_job
        assert _action(client, first, "render").status_code == 409
        persisted = client.get(f"{reviewed_path}/plans").json()[0]["plan"]
        assert "".join(scene.get("narration", "") for scene in persisted["scenes"]) == script
        assert persisted["scenes"][1]["narrativeTrace"]["delivery"] == "silent"
        assert {source["kind"] for source in persisted["narrativeLayout"]["sources"]} == {
            "prompt",
            "description",
            "objective",
            "script",
        }
        invalid = client.post(
            f"{reviewed_path}/plans", json={"expectedVersion": first["version"], "plan": _PLAN}
        )
        assert (
            invalid.status_code == 422
            and invalid.json()["issues"][0]["code"] == "NARRATIVE_INVALID"
        )
        changed = client.post(
            f"{reviewed_path}/plans", json={"expectedVersion": first["version"], "plan": persisted}
        )
        changed.raise_for_status()
        second = cast(dict[str, object], changed.json())
        assert _action(client, first, "approve").status_code == 409
        assert _action(client, second, "approve").status_code == 503
        with (
            _workers(client, config, _RENDER_CHECKS),
            _workers(
                client,
                config,
                dict.fromkeys(("audio.generate", "audio.align")),
                voices=("es_MX-ald-medium",),
            ),
        ):
            approved = _action(client, second, "approve")
            assert approved.status_code == 202 and approved.json()["state"] == "AUDIO_GENERATING"
            assert approved.json()["planVersion"] == second["planVersion"]
            continuous = _create(client, "ASSISTED", executionPolicy="CONTINUOUS")
            started = _action(client, continuous, "generate")
            assert started.status_code == 202
            _deliver_plan(client, config, cast(dict[str, object], started.json()))
            assert _wait_state(client, str(continuous["id"]), "COMPILING")["planVersion"] == 1
            reused = _create(client, "ASSISTED", plan=True)
            policy = client.put(
                f"/api/v1/productions/{reused['id']}/execution-policy",
                json={
                    "expectedVersion": reused["version"],
                    "executionPolicy": "CONTINUOUS",
                },
            )
            assert (
                policy.status_code == 200 and policy.json()["planVersion"] == reused["planVersion"]
            )
            assert (
                _action(client, cast(dict[str, object], policy.json()), "render").json()["state"]
                == "COMPILING"
            )
            interrupted = _action(
                client, _create(client, "ASSISTED", executionPolicy="CONTINUOUS"), "generate"
            )
            assert interrupted.status_code == 202
        pending = cast(dict[str, object], interrupted.json())
        _deliver_plan(client, config, pending)
        assert _wait_state(client, str(pending["id"]), "PLAN_VALIDATED")["planVersion"] == 1
        assert (
            _action(
                client, _wait_state(client, str(pending["id"]), "PLAN_VALIDATED"), "render"
            ).status_code
            == 503
        )


def test_historical_automatic_remains_continuous_and_keeps_its_artifacts(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    with (
        TestClient(
            create_app(config), backend_options={"loop_factory": asyncio.SelectorEventLoop}
        ) as client,
        _workers(client, config, {"creative.plan": None, **_RENDER_CHECKS}),
    ):
        record = _create(client, "ASSISTED")
        identifier = str(record["id"])
        path = f"/api/v1/productions/{identifier}"
        dsn = make_url(verified_url(config.database_url, "apve_app")).set(drivername="postgresql")
        with psycopg.connect(dsn.render_as_string(hide_password=False)) as connection:
            connection.execute(
                """UPDATE production.productions SET brief = (brief - 'executionPolicy')
                   || '{"mode":"AUTOMATIC"}'::jsonb, workflow_version = '1.0.0' WHERE id = %s""",
                (identifier,),
            )
        assert client.get(path).json()["brief"]["mode"] == "AUTOMATIC"
        started = client.post(f"{path}/start")
        assert started.status_code == 202 and started.json()["state"] == "PLANNING"
        _deliver_plan(client, config, cast(dict[str, object], started.json()))
        current = _wait_state(client, identifier, "COMPILING")
        assert current["workflowVersion"] == "1.0.0" and current["planVersion"] == 1
        assert client.get(path).json()["brief"]["mode"] == "AUTOMATIC"
        assert client.get(f"{path}/artifacts").json()[0]["kind"] == "plan"


def test_studio_to_orchestrator_without_rendering(tmp_path: Path) -> None:
    config = _configuration(tmp_path)
    if os.environ.get("APVE_E2E_READINESS") != "1":
        pytest.skip("Use the isolated integration runner with -Studio")
    asyncio.run(_isolated_studio(config), loop_factory=asyncio.SelectorEventLoop)


async def _isolated_studio(config: ApiConfig) -> None:
    studio = "http://127.0.0.1:3102"
    app = create_app(config)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[studio],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "Last-Event-ID", "X-Correlation-ID"],
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        api = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(15), httpx.AsyncClient(timeout=1) as health:
                while True:
                    try:
                        if (await health.get(f"{api}/health/live")).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    await asyncio.sleep(0.1)
            await _run_studio_browser(config, studio, api)
        finally:
            server.should_exit = True
            await serving


async def _run_studio_browser(config: ApiConfig, studio: str, api: str) -> None:
    broker = await RabbitBroker.connect(config.rabbitmq_url)
    worker_id = f"test-{uuid4()}"
    render_id = f"test-{uuid4()}"
    storage = LocalStorage(config.storage_root)
    delivered: list[str] = []
    compiled = asyncio.Event()
    try:
        async with httpx.AsyncClient(
            base_url=api, headers={"Authorization": f"Bearer {config.token}"}
        ) as client:
            worker = WorkerSession(broker, client, storage, worker_id)
            project = await client.post("/api/v1/projects", json={"name": "Disponibilidad E2E"})
            project.raise_for_status()
            project_id = project.json()["id"]

            async def plan(work: WorkContext) -> list[ArtifactReference]:
                if work.job.type == "creative.narrative":
                    return [work.write_document("narrative.json", _NARRATIVE)]
                return [work.write_document("plan.json", _COMPOSITION)]

            async def receive(envelope: MessageEnvelope) -> None:
                if not isinstance(envelope.payload, ProductionJob):
                    return
                production = await client.get(f"/api/v1/productions/{envelope.production_id}")
                if not production.is_success or production.json()["projectId"] != project_id:
                    return
                kind = envelope.payload.type
                if kind in {"creative.narrative", "creative.compose"}:
                    delivered.append(kind)
                    await worker.process(envelope, plan)
                elif kind == "render.compile":
                    delivered.append(kind)
                    compiled.set()

            reporting: list[asyncio.Task[None]] = []

            async def availability(identifier: str, kinds: tuple[str, ...]) -> None:
                await report_availability(
                    client, identifier, storage, lambda: {"checks": dict.fromkeys(kinds)}, kinds
                )

            for identifier, kinds in (
                (worker_id, ("creative.narrative", "creative.compose")),
                (render_id, tuple(_RENDER_CHECKS)),
            ):
                for kind in kinds:
                    await broker.consume_jobs(kind, receive, worker_id=identifier)
                reporting.append(asyncio.create_task(availability(identifier, kinds)))
            try:
                result = await asyncio.to_thread(
                    subprocess.run,
                    [
                        "node",
                        "node_modules/@playwright/test/cli.js",
                        "test",
                        "--project=flows",
                    ],
                    cwd=_FRONTEND,
                    check=False,
                    timeout=145,
                    env={
                        **os.environ,
                        "NEXT_PUBLIC_APVE_API_URL": api,
                        "APVE_STUDIO_URL": studio,
                        "APVE_E2E_OUTPUT_DIR": str(config.storage_root / "browser-results"),
                        "APVE_E2E_READINESS": "1",
                        "APVE_E2E_LIVE": "0",
                        "APVE_E2E_NOTIFICATION": "0",
                        "APVE_E2E_PROJECTS": "0",
                    },
                )
                assert result.returncode == 0
                async with asyncio.timeout(8):
                    await compiled.wait()
                assert delivered == ["creative.narrative", "creative.compose", "render.compile"]
            finally:
                for task in reporting:
                    task.cancel()
                for task in reporting:
                    with suppress(asyncio.CancelledError):
                        await task
    finally:
        await broker.close()
