from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from apve.shared_kernel.contracts import CreativePlan, TemplateProfile

from ..application.templates import (
    ProjectTemplateUpdate,
    ProjectTemplateView,
    ProjectTemplateWrite,
    TemplateConflict,
    TemplateMissing,
)
from .templates import ProjectTemplateStore


def project_templates_router(
    engine_provider: Callable[[Request], AsyncEngine],
    describe: Callable[[CreativePlan], TemplateProfile] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/projects/{project_id}/templates", tags=["project-templates"])

    def with_profile(item: ProjectTemplateView) -> ProjectTemplateView:
        if describe is not None:
            try:
                item.profile = describe(item.plan)
            except ValueError as error:
                item.template_issue = str(error)
        return item

    @router.get("", response_model_exclude_unset=True)
    async def list_templates(
        request: Request,
        project_id: UUID,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[ProjectTemplateView]:
        try:
            items = await ProjectTemplateStore(engine_provider(request)).list(
                str(project_id), limit, offset
            )
            return [with_profile(item) for item in items]
        except TemplateMissing as error:
            raise HTTPException(404, str(error)) from error

    @router.post("", status_code=201, response_model_exclude_unset=True)
    async def create_template(
        request: Request, project_id: UUID, data: ProjectTemplateWrite
    ) -> ProjectTemplateView:
        try:
            return with_profile(
                await ProjectTemplateStore(engine_provider(request)).create(str(project_id), data)
            )
        except TemplateMissing as error:
            raise HTTPException(404, str(error)) from error

    @router.get("/{template_id}", response_model_exclude_unset=True)
    async def get_template(
        request: Request,
        project_id: UUID,
        template_id: UUID,
        revision: Annotated[int | None, Query(ge=1)] = None,
    ) -> ProjectTemplateView:
        try:
            return with_profile(
                await ProjectTemplateStore(engine_provider(request)).get(
                    str(project_id), str(template_id), revision
                )
            )
        except TemplateMissing as error:
            raise HTTPException(404, str(error)) from error

    @router.put("/{template_id}", response_model_exclude_unset=True)
    async def update_template(
        request: Request, project_id: UUID, template_id: UUID, data: ProjectTemplateUpdate
    ) -> ProjectTemplateView:
        try:
            return with_profile(
                await ProjectTemplateStore(engine_provider(request)).update(
                    str(project_id), str(template_id), data
                )
            )
        except TemplateMissing as error:
            raise HTTPException(404, str(error)) from error
        except TemplateConflict as error:
            raise HTTPException(409, str(error)) from error

    return router
