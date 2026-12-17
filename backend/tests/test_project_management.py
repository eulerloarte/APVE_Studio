import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from apve.bootstrap.api import create_app
from apve.infrastructure.database.connection import runtime_engine
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.production.public import Missing, ProductionCreate, ProductionStore, StartRequest
from apve.modules.projects.public import (
    ProjectConfigView,
    ProjectConfigWrite,
    ProjectConflict,
    ProjectCreate,
    ProjectMissing,
    ProjectStore,
)
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import ArtifactReference


def _project_snapshot(revision: int) -> dict[str, object]:
    example = Path(__file__).resolve().parents[1] / "examples" / "technology-motion.json"
    plan = json.loads(example.read_text(encoding="utf-8"))
    return {
        "expectedRevision": revision,
        "plan": plan,
        "draftVoiceProfileId": "piper-voice-test",
        "skin": {"preset": "plum", "accent": "#A433ee"},
    }


def test_project_snapshot_preserves_wire_fields_and_requires_all_sections() -> None:
    wire = _project_snapshot(0)
    model = ProjectConfigWrite.model_validate(wire)
    assert model.snapshot() == {
        key: value for key, value in wire.items() if key != "expectedRevision"
    }
    without_skin = {key: value for key, value in wire.items() if key != "skin"}
    with pytest.raises(ValidationError, match="skin"):
        ProjectConfigWrite.model_validate(without_skin)
    with pytest.raises(ValidationError, match="accent"):
        ProjectConfigWrite.model_validate(wire | {"skin": {"preset": "plum", "accent": "#GG2233"}})


def test_legacy_project_reads_only_its_draft_voice() -> None:
    config = ProjectStore._config_view(  # pyright: ignore[reportPrivateUsage]
        3,
        {
            "plan": None,
            "skin": None,
            "preferences": {
                "mode": "ASSISTED",
                "audioMode": "generated",
                "voiceProfileId": "legacy-voice",
                "narrativeProvider": "CHATGPT",
            },
        },
        datetime.now(UTC),
    )
    assert config.draft_voice_profile_id == "legacy-voice"
    assert "preferences" not in config.model_dump(by_alias=True)


@pytest.mark.integration
def test_project_save_and_delete_are_scoped_to_an_isolated_database(tmp_path: Path) -> None:
    database_url = os.environ.get("APVE_TEST_DATABASE_URL")
    if not database_url or os.environ.get("APVE_ISOLATED_TEST") != "1":
        pytest.skip("Requires APVE_ISOLATED_TEST=1 and an isolated migrated APVE_TEST_DATABASE_URL")
    asyncio.run(_integration(database_url, tmp_path), loop_factory=asyncio.SelectorEventLoop)


async def _integration(database_url: str, tmp_path: Path) -> None:
    engine = runtime_engine(database_url)
    projects = ProjectStore(engine)
    productions = ProductionStore(engine, LocalStorage(tmp_path), create_template_plan)
    project = await projects.create(ProjectCreate(name=f"Project test {uuid4()}"))
    neighbor = await projects.create(ProjectCreate(name=f"Neighbor test {uuid4()}"))
    app = create_app()
    app.state.services = SimpleNamespace(projects=projects)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1")
    project_path = f"/api/v1/projects/{project.id}"
    production_id: str | None = None
    deleted = False
    try:
        initial = await projects.get_config(project.id)
        assert (
            initial.revision,
            initial.plan,
            initial.draft_voice_profile_id,
            initial.skin,
            initial.updated_at,
        ) == (
            0,
            None,
            None,
            None,
            None,
        )
        response = await http.get(f"{project_path}/config")
        assert response.status_code == 200
        assert response.json() == {
            "revision": 0,
            "plan": None,
            "draftVoiceProfileId": None,
            "skin": None,
            "updatedAt": None,
        }
        upload = ArtifactReference.model_validate(
            {
                "id": str(uuid4()),
                "uri": f"uploads/{uuid4()}.wav",
                "sha256": "ab" * 32,
                "mediaType": "audio/wav",
                "byteSize": 16,
            }
        )
        await productions.register_upload(upload, project.id)
        response = await http.put(f"{project_path}/config", json=_project_snapshot(0))
        assert response.status_code == 200
        first = await projects.get_config(project.id)
        assert first.revision == 1 and first.updated_at is not None
        assert response.json() == first.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert (
            await http.put(f"{project_path}/config", json=_project_snapshot(0))
        ).status_code == 409
        assert (
            await http.put(
                f"{project_path}/config",
                json=_project_snapshot(1) | {"preferences": {"mode": "ASSISTED"}},
            )
        ).status_code == 422

        next_request = ProjectConfigWrite.model_validate(_project_snapshot(1))
        outcomes = await asyncio.gather(
            projects.save_config(project.id, next_request),
            projects.save_config(project.id, next_request),
            return_exceptions=True,
        )
        assert sum(isinstance(item, ProjectConfigView) for item in outcomes) == 1
        assert sum(isinstance(item, ProjectConflict) for item in outcomes) == 1
        assert (await projects.get_config(project.id)).revision == 2

        production = await productions.create(
            ProductionCreate.model_validate(
                {
                    "projectId": project.id,
                    "brief": {
                        "schemaVersion": "1.0.0",
                        "topic": "Eliminar el proyecto",
                        "objective": "Validar integridad",
                        "audience": "Operadores",
                        "language": "es",
                        "targetDurationSeconds": 70,
                        "mode": "ASSISTED",
                    },
                }
            )
        )
        production_id = production.id
        await productions.start(
            production_id,
            str(uuid4()),
            request=StartRequest(action="generate", expectedVersion=production.version),
        )
        response = await http.delete(project_path)
        assert response.status_code == 409
        assert "producciones activas" in response.json()["detail"]
        assert (await projects.get_config(project.id)).revision == 2

        await productions.cancel(production_id, str(uuid4()))
        response = await http.delete(project_path)
        assert response.status_code == 204 and response.content == b""
        deleted = True
        assert (await http.delete(project_path)).status_code == 404
        assert await projects.get(project.id) is None
        assert await projects.get(neighbor.id) is not None
        with pytest.raises(ProjectMissing):
            await projects.get_config(project.id)
        with pytest.raises(Missing):
            await productions.get(production_id)
        with pytest.raises(Missing):
            await productions.get_artifact(upload.id)
        with pytest.raises(Missing, match="Project was not found"):
            await productions.register_upload(upload, project.id)
    finally:
        await http.aclose()
        if not deleted:
            if production_id is not None:
                await productions.cancel(production_id, str(uuid4()))
            await projects.delete(project.id)
        await projects.delete(neighbor.id)
        await engine.dispose()
