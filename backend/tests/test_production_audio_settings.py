import asyncio
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from apve.bootstrap.api import create_app
from apve.infrastructure.database.connection import runtime_engine
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.production.public import ProductionCreate, ProductionStore, State
from apve.modules.projects.public import ProjectCreate, ProjectStore
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import CreativePlan

_VOICE = "es_MX-ald-medium"


def _scene_plan(narration: str | None = None) -> CreativePlan:
    return CreativePlan.model_validate(
        {
            "schemaVersion": "1.0.0",
            "title": "Prueba de voz por escena",
            "narrative": "Comprobar que el audio conserva el guion editado.",
            "scenes": [
                {
                    "id": "introduccion",
                    "narrativePurpose": "Presentar el video",
                    "strategy": "composition",
                    "targetDurationSeconds": 5,
                    "layers": [],
                    **({"narration": narration} if narration else {}),
                }
            ],
        }
    )


@pytest.mark.parametrize(
    "settings",
    [
        {"audioMode": "generated"},
        {"audioMode": "generated", "voiceProfileId": "voz-desconocida"},
        {"audioMode": "imported"},
        {"audioMode": "none", "voiceProfileId": _VOICE},
    ],
)
async def test_production_audio_rejects_unknown_or_inconsistent_settings(
    settings: dict[str, str],
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        response = await client.put(
            f"/api/v1/productions/{uuid4()}/audio-settings", json={"expectedVersion": 1, **settings}
        )
    assert response.status_code == 422


@pytest.mark.integration
def test_production_audio_updates_editable_drafts_and_uses_scene_script(tmp_path: Path) -> None:
    url = os.environ.get("APVE_TEST_DATABASE_URL")
    if not url or os.environ.get("APVE_ISOLATED_TEST") != "1":
        pytest.skip("Requires APVE_ISOLATED_TEST=1 and an isolated migrated APVE_TEST_DATABASE_URL")
    asyncio.run(_check_audio_settings(url, tmp_path), loop_factory=asyncio.SelectorEventLoop)


async def _check_audio_settings(url: str, tmp_path: Path) -> None:
    engine = runtime_engine(url)
    projects = ProjectStore(engine)
    store = ProductionStore(engine, LocalStorage(tmp_path), create_template_plan)
    app = create_app()
    app.state.services = SimpleNamespace(productions=store)
    try:
        project = await projects.create(ProjectCreate(name=f"Narración de escena {uuid4()}"))
        production = await store.create(
            ProductionCreate.model_validate(
                {
                    "projectId": project.id,
                    "brief": {
                        "schemaVersion": "1.0.0",
                        "topic": "Producción de prueba",
                        "objective": "Validar el guardado de la voz",
                        "audience": "Equipo",
                        "language": "es-PE",
                        "targetDurationSeconds": 70,
                        "mode": "MANUAL",
                        "audioMode": "none",
                    },
                }
            )
        )
        initial = production.brief.wire()
        path = f"/api/v1/productions/{production.id}"
        generated = {"audioMode": "generated", "voiceProfileId": _VOICE}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            voice = await client.put(
                f"{path}/audio-settings", json={"expectedVersion": production.version, **generated}
            )
            assert voice.status_code == 200
            version = voice.json()["version"]
            assert voice.json()["planVersion"] == 0
            assert voice.json()["brief"] == initial | generated

            blank = await client.post(
                f"{path}/plans", json={"expectedVersion": version, "plan": _scene_plan().wire()}
            )
            assert blank.status_code == 201
            missing_script = await client.post(
                f"{path}/start",
                json={
                    "action": "render",
                    "expectedVersion": blank.json()["version"],
                    "expectedPlanVersion": blank.json()["planVersion"],
                },
            )
            assert missing_script.status_code == 422
            assert missing_script.json()["issues"][0]["code"] == "AUDIO_SCRIPT_REQUIRED"
            version = blank.json()["version"]

            script = "Este guion nuevo se oye en la escena."
            save = {"expectedVersion": version, "plan": _scene_plan(script).wire(), **generated}
            writes = await asyncio.gather(
                client.put(f"{path}/audio-settings", json=save),
                client.put(f"{path}/audio-settings", json=save),
            )
            assert sorted(response.status_code for response in writes) == [200, 409]
            assert [
                item.plan.scenes[0].narration for item in await store.list_plans(production.id)
            ] == [
                None,
                script,
            ]

            saved = next(response.json() for response in writes if response.status_code == 200)
            started = await client.post(
                f"{path}/start",
                json={
                    "action": "render",
                    "expectedVersion": saved["version"],
                    "expectedPlanVersion": saved["planVersion"],
                },
            )
            assert started.status_code == 202
            assert started.json()["state"] == State.AUDIO_GENERATING
            assert started.json()["brief"]["voiceProfileId"] == _VOICE
            disable = {"expectedVersion": started.json()["version"], "audioMode": "none"}
            assert (await client.put(f"{path}/audio-settings", json=disable)).status_code == 409
            literal = " El guion original.\r\nOtra frase."
            other = await store.create(
                ProductionCreate.model_validate(
                    {
                        "projectId": project.id,
                        "brief": initial | {"script": literal},
                    }
                )
            )
            voice_only = await client.put(
                f"/api/v1/productions/{other.id}/audio-settings",
                json={"expectedVersion": other.version, **generated},
            )
            assert voice_only.status_code == 200
            assert voice_only.json()["brief"]["script"] == literal

            cancelled = await client.post(f"{path}/cancel")
            assert cancelled.json()["state"] == State.CANCELLED
            disable["expectedVersion"] = cancelled.json()["version"]
            assert (await client.put(f"{path}/audio-settings", json=disable)).status_code == 409
        await projects.delete(project.id)
    finally:
        await engine.dispose()
