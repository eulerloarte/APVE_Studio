import asyncio
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from apve.shared_kernel.contracts import Dataset

from .datasets import MAX_UPLOAD, DatasetError, import_dataset

__all__ = ["DatasetError", "analytics_router", "import_dataset"]


class UsageSummary(BaseModel):
    productions: int
    creative_calls: int = Field(serialization_alias="creativeCalls")
    calls_with_usage: int = Field(serialization_alias="callsWithUsage")
    total_tokens: int | None = Field(serialization_alias="totalTokens")
    estimated_context_tokens: int = Field(serialization_alias="estimatedContextTokens")
    calls_with_unknown_usage: int = Field(serialization_alias="callsWithUnknownUsage")


async def _usage(engine: AsyncEngine) -> UsageSummary:
    async with engine.connect() as connection:
        result = (
            await connection.execute(
                text(
                    """
                    SELECT
                        (SELECT count(*) FROM production.productions) AS productions,
                        count(*) FILTER (WHERE status <> 'reserved') AS creative_calls,
                        count(reported_tokens) AS calls_with_usage,
                        sum(reported_tokens) AS total_tokens,
                        coalesce(sum(context_tokens) FILTER (WHERE status <> 'reserved'), 0)
                            AS estimated_context_tokens,
                        count(*) FILTER (WHERE status <> 'reserved' AND reported_tokens IS NULL)
                            AS calls_with_unknown_usage
                    FROM intelligence.budget_reservations
                    """
                )
            )
        ).mappings().one()
    return UsageSummary.model_validate(dict(result))


def analytics_router(engine_provider: Callable[[Request], AsyncEngine]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

    @router.get("/usage")
    async def usage(engine: Annotated[AsyncEngine, Depends(engine_provider)]) -> UsageSummary:
        return await _usage(engine)

    @router.post("/datasets/import", response_model_exclude_unset=True)
    async def dataset_upload(
        file: Annotated[UploadFile, File()],
        title: Annotated[str, Form(min_length=1, max_length=120)],
        source: Annotated[str, Form(min_length=1, max_length=120)],
    ) -> Dataset:
        try:
            contents = await file.read(MAX_UPLOAD + 1)
            if len(contents) > MAX_UPLOAD:
                raise HTTPException(413, "El archivo excede 4 MiB.")
            return await asyncio.to_thread(import_dataset, contents, file.filename or "", title, source)
        except DatasetError as error:
            raise HTTPException(422, str(error)) from error
        finally:
            await file.close()

    return router
