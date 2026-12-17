import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, TypeAdapter
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from apve.shared_kernel.contracts import AssetRequest, RegistrySnapshot, ResourceManifest

from ..domain.catalog import RegistryError
from .persistence import RegistryStore

type Kind = Literal["COMPONENT", "ASSET", "MOTION", "TEMPLATE", "THEME"]


class SkillEntry(BaseModel):
    id: str
    version: str
    description: str
    activation: list[str]
    scope: Literal["creative", "development"]


def registry_router(engine_provider: Callable[[Request], AsyncEngine]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/registry", tags=["registry"])

    def store(request: Request) -> RegistryStore:
        return RegistryStore(engine_provider(request))

    @router.get("/resources", response_model_exclude_unset=True)
    async def get_resources(
        registry: Annotated[RegistryStore, Depends(store)],
        query: str = Query(default="", max_length=120),
        kind: Kind | None = None,
        tag: str | None = Query(default=None, max_length=192),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[ResourceManifest]:
        return await registry.search(query, kind, tag, limit=limit, offset=offset)

    @router.get("/templates", response_model_exclude_unset=True)
    async def get_templates(
        registry: Annotated[RegistryStore, Depends(store)],
        query: str = Query(default="", max_length=120),
    ) -> list[ResourceManifest]:
        return await registry.search(query, "TEMPLATE")

    @router.get("/skills")
    def get_skills() -> list[SkillEntry]:
        path = Path(__file__).resolve().parents[5] / "skills" / "index.json"
        if not path.exists():
            return []
        return TypeAdapter(list[SkillEntry]).validate_python(
            json.loads(path.read_text(encoding="utf-8"))
        )

    @router.get("/snapshots/{identifier}", response_model_exclude_unset=True)
    async def get_snapshot(
        identifier: str,
        registry: Annotated[RegistryStore, Depends(store)],
    ) -> RegistrySnapshot:
        result = await registry.get_snapshot(identifier)
        if result is None:
            raise HTTPException(404, "Snapshot de recursos inexistente")
        return result

    @router.post("/asset-requests", response_model_exclude_unset=True, status_code=201)
    async def create_request(
        data: AssetRequest,
        registry: Annotated[RegistryStore, Depends(store)],
    ) -> AssetRequest:
        try:
            return await registry.create_asset_request(data)
        except RegistryError as error:
            raise HTTPException(409, str(error)) from error
        except IntegrityError as error:
            raise HTTPException(
                422, "La solicitud debe referir a una producción existente"
            ) from error

    @router.get("/asset-requests/{identifier}", response_model_exclude_unset=True)
    async def get_request(
        identifier: str,
        registry: Annotated[RegistryStore, Depends(store)],
    ) -> AssetRequest:
        result = await registry.get_asset_request(identifier)
        if result is None:
            raise HTTPException(404, "Solicitud de recurso inexistente")
        return result

    return router
