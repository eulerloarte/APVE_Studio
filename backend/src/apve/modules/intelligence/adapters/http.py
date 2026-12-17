from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from apve.shared_kernel.contracts import ProductionBrief

from ..domain.budget import BudgetDenied
from .persistence import CreativeBudgetStore, Reservation, ReservationRequest, RunOutcome


def intelligence_router(
    engine_provider: Callable[[Request], AsyncEngine],
    require_worker: Callable[[Request, str | None], None],
    authorize: Callable[[str, int, Request, str], Awaitable[tuple[str, ProductionBrief]]],
) -> APIRouter:
    router = APIRouter(prefix="/internal/v1/creative", tags=["creative-worker"])

    @router.post("/{job_id}/reserve", response_model=Reservation)
    async def reserve(
        request: Request,
        job_id: UUID,
        body: ReservationRequest,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Reservation:
        require_worker(request, authorization)
        production_id, brief = await authorize(
            str(job_id), body.fencing_token, request, body.operation
        )
        try:
            return await CreativeBudgetStore(engine_provider(request)).reserve(
                production_id,
                brief,
                str(job_id),
                body,
            )
        except BudgetDenied as error:
            raise HTTPException(429, str(error)) from error

    @router.post("/{job_id}/report", status_code=204, response_class=Response)
    async def report(
        request: Request,
        job_id: UUID,
        body: RunOutcome,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Response:
        require_worker(request, authorization)
        try:
            await CreativeBudgetStore(engine_provider(request)).report(str(job_id), body)
        except BudgetDenied as error:
            raise HTTPException(409, str(error)) from error
        return Response(status_code=204)

    return router
