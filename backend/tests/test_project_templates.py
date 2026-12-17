import asyncio
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from apve.infrastructure.database.connection import runtime_engine
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.production.public import ProductionCreate, ProductionStore, StartRequest, State
from apve.modules.projects.public import (
    ProjectCreate,
    ProjectStore,
    ProjectTemplateView,
    project_templates_router,
)
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import CreativePlan


@pytest.mark.integration
def test_project_templates_are_scoped_and_retain_saved_revisions(tmp_path: Path) -> None:
    url = os.environ.get("APVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("APVE_TEST_DATABASE_URL must point to an isolated migrated database")
    source = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "narrated-templates"
        / "technology-motion.json"
    )
    plan = CreativePlan.model_validate_json(source.read_bytes())
    asyncio.run(_template_flow(url, tmp_path, plan), loop_factory=asyncio.SelectorEventLoop)


async def _template_flow(url: str, tmp_path: Path, plan: CreativePlan) -> None:
    engine = runtime_engine(url)
    app = FastAPI()
    app.include_router(project_templates_router(lambda _: engine))
    try:
        projects = ProjectStore(engine)
        project = await projects.create(ProjectCreate(name="Template revisions fixture"))
        other = await projects.create(ProjectCreate(name="Unrelated templates fixture"))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            base = f"/api/v1/projects/{project.id}/templates"
            created = await client.post(base, json={"name": "Plan guardado", "plan": plan.wire()})
            assert created.status_code == 201
            first = ProjectTemplateView.model_validate(
                {
                    "id": created.json()["id"],
                    "project_id": created.json()["projectId"],
                    "name": created.json()["name"],
                    "revision": created.json()["revision"],
                    "plan": created.json()["plan"],
                    "created_at": created.json()["createdAt"],
                    "updated_at": created.json()["updatedAt"],
                }
            )
            assert first.revision == 1
            path = f"{base}/{first.id}"
            modified = plan.wire() | {"title": "Título editado"}
            update = {"name": "Revisión dos", "plan": modified, "expectedRevision": 1}
            changed = await client.put(path, json=update)
            assert changed.status_code == 200 and changed.json()["revision"] == 2
            assert (await client.put(path, json=update)).status_code == 409
            assert (await client.get(f"{path}?revision=1")).json()["plan"]["title"] == plan.title
            assert (await client.get(path)).json()["plan"]["title"] == "Título editado"
            assert (await client.get(base)).json()[0]["revision"] == 2
            assert (
                await client.get(f"/api/v1/projects/{other.id}/templates/{first.id}")
            ).status_code == 404
            other_response = await client.post(
                f"/api/v1/projects/{other.id}/templates",
                json={"name": "Descartable", "plan": plan.wire()},
            )
            assert other_response.status_code == 201
            other_template = str(other_response.json()["id"])

        store = ProductionStore(engine, LocalStorage(tmp_path), create_template_plan)
        production = await store.create(
            ProductionCreate.model_validate(
                {
                    "projectId": project.id,
                    "brief": {
                        "schemaVersion": "1.0.0",
                        "topic": plan.title,
                        "objective": plan.narrative,
                        "audience": "Operadores",
                        "language": "es-MX",
                        "targetDurationSeconds": 80,
                        "mode": "TEMPLATE",
                        "audioMode": "generated",
                        "voiceProfileId": "es_MX-ald-medium",
                        "template": {"componentId": "template.technology", "version": "2.0.0"},
                    },
                }
            )
        )
        try:
            started = await store.start(
                production.id,
                str(uuid4()),
                request=StartRequest(action="generate", expectedVersion=production.version),
            )
            assert started.state == State.AUDIO_GENERATING
            saved = await store.list_plans(production.id)
            assert [scene.id for scene in saved[0].plan.scenes] == [
                scene.id for scene in plan.scenes
            ]
            assert [scene.narration for scene in saved[0].plan.scenes] == [
                scene.narration for scene in plan.scenes
            ]
        finally:
            await store.cancel(production.id, str(uuid4()))

        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM core.projects WHERE id=:id"), {"id": other.id}
            )
            expected = await connection.scalar(
                text("SELECT count(*) FROM core.project_template_versions WHERE template_id=:id"),
                {"id": first.id},
            )
            assert expected == 2
            remaining = await connection.scalar(
                text("SELECT count(*) FROM core.project_template_versions WHERE template_id=:id"),
                {"id": other_template},
            )
            assert remaining == 0
    finally:
        await engine.dispose()
