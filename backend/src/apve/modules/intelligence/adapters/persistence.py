from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    case,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncEngine

from apve.shared_kernel.contracts import ProductionBrief

from ..domain.budget import BudgetDenied, creative_budget

metadata = MetaData()
budgets = Table(
    "budget_limits",
    metadata,
    Column("production_id", String(36), primary_key=True),
    Column("limits", JSONB, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    schema="intelligence",
)
reservations = Table(
    "budget_reservations",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("production_id", String(36), nullable=False),
    Column("job_id", String(36), nullable=False),
    Column("fencing_token", Integer, nullable=False),
    Column("operation", String(16), nullable=False),
    Column("context_tokens", Integer),
    Column("candidate_count", Integer, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False),
    Column("reported_tokens", Integer),
    Column("report", JSONB),
    schema="intelligence",
)


class ReservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    fencing_token: int = Field(ge=1, alias="fencingToken")
    operation: Literal["narrative", "plan", "repair", "review"]
    context_tokens: int | None = Field(default=None, ge=1, le=250000, alias="contextTokens")
    candidate_count: int = Field(ge=0, le=1000, alias="candidateCount")


class Reservation(BaseModel):
    id: str
    expires_at: datetime = Field(serialization_alias="expiresAt")


class RunOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    fencing_token: int = Field(ge=1, alias="fencingToken")
    status: Literal["succeeded", "failed", "auth", "quota", "cancelled"]
    duration_ms: int = Field(ge=0, le=3600000, alias="durationMs")
    input_tokens: int | None = Field(ge=0, alias="inputTokens")
    cached_input_tokens: int | None = Field(ge=0, alias="cachedInputTokens")
    output_tokens: int | None = Field(ge=0, alias="outputTokens")
    session_id: str | None = Field(max_length=128, alias="sessionId")
    model: str | None = Field(max_length=128)
    provider: Literal["CODEX_SDK", "CHATGPT"] | None = None
    plan_version: int | None = Field(default=None, ge=1, alias="planVersion")
    attempt: int | None = Field(default=None, ge=1)


class CreativeBudgetStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def reserve(
        self,
        production_id: str,
        brief: ProductionBrief,
        job_id: str,
        request: ReservationRequest,
    ) -> Reservation:
        limits = creative_budget(brief)
        if (
            request.context_tokens is not None
            and request.context_tokens > limits.max_context_tokens
            or request.candidate_count > limits.max_candidates
        ):
            raise BudgetDenied("El contexto creativo supera la autorización")
        async with self.engine.begin() as connection:
            await connection.execute(
                insert(budgets)
                .values(
                    production_id=production_id,
                    limits=limits.values(),
                    started_at=datetime.now(UTC),
                )
                .on_conflict_do_nothing(index_elements=[budgets.c.production_id])
            )
            budget = (
                (
                    await connection.execute(
                        select(budgets)
                        .where(
                            budgets.c.production_id == production_id,
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .one()
            )
            if budget["limits"] != limits.values():
                raise BudgetDenied("El presupuesto de esta producción ya está fijado")
            now = datetime.now(UTC)
            previous = (
                (
                    await connection.execute(
                        select(reservations).where(
                            reservations.c.id == request.id,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if previous is not None:
                if (
                    previous["production_id"] != production_id
                    or previous["job_id"] != job_id
                    or previous["fencing_token"] != request.fencing_token
                    or previous["operation"] != request.operation
                    or previous["context_tokens"] != request.context_tokens
                    or previous["candidate_count"] != request.candidate_count
                    or previous["status"] != "reserved"
                    or previous["expires_at"] <= now
                ):
                    raise BudgetDenied("La reserva ya identifica otra ejecución")
                return Reservation(id=request.id, expires_at=previous["expires_at"])

            maximum_ms = limits.max_seconds * 1000
            charged_ms = case(
                (
                    reservations.c.status == "reserved",
                    func.coalesce(reservations.c.report["allottedMs"].as_integer(), maximum_ms),
                ),
                else_=func.coalesce(reservations.c.report["durationMs"].as_integer(), 0),
            )
            totals = (
                await connection.execute(
                    select(
                        func.count(),
                        func.count().filter(reservations.c.operation == "repair"),
                        func.count().filter(
                            reservations.c.status == "reserved", reservations.c.expires_at > now
                        ),
                        func.coalesce(
                            func.sum(
                                func.greatest(
                                    reservations.c.reported_tokens, reservations.c.context_tokens
                                )
                            ),
                            0,
                        ),
                        func.coalesce(func.sum(charged_ms), 0),
                    ).where(reservations.c.production_id == production_id)
                )
            ).one()
            calls, repairs, active, tokens, milliseconds = (int(value) for value in totals)
            allotted_ms = (maximum_ms - milliseconds) // limits.max_concurrency
            if allotted_ms < 1 or calls >= limits.max_calls or active >= limits.max_concurrency:
                raise BudgetDenied("Límite de tiempo, llamadas o concurrencia alcanzado")
            if request.operation == "repair" and repairs >= limits.max_repairs:
                raise BudgetDenied("Límite de reparaciones alcanzado")
            if (
                request.context_tokens is not None
                and tokens + request.context_tokens > limits.target_tokens
            ):
                raise BudgetDenied("Presupuesto objetivo de tokens alcanzado")

            deadline = now + timedelta(milliseconds=allotted_ms)
            await connection.execute(
                insert(reservations).values(
                    id=request.id,
                    production_id=production_id,
                    job_id=job_id,
                    fencing_token=request.fencing_token,
                    operation=request.operation,
                    context_tokens=request.context_tokens,
                    candidate_count=request.candidate_count,
                    expires_at=deadline,
                    status="reserved",
                    report={"allottedMs": allotted_ms},
                )
            )
            return Reservation(id=request.id, expires_at=deadline)

    async def report(self, job_id: str, outcome: RunOutcome) -> None:
        if (
            outcome.cached_input_tokens is not None
            and outcome.input_tokens is not None
            and outcome.cached_input_tokens > outcome.input_tokens
        ):
            raise BudgetDenied("El uso de caché supera la cantidad de tokens de entrada")
        output = outcome.model_dump(mode="json", by_alias=True, exclude_unset=True)
        total = (
            outcome.input_tokens + outcome.output_tokens
            if outcome.input_tokens is not None and outcome.output_tokens is not None
            else None
        )
        async with self.engine.begin() as connection:
            current = (
                (
                    await connection.execute(
                        select(reservations)
                        .where(
                            reservations.c.id == outcome.id,
                            reservations.c.job_id == job_id,
                            reservations.c.fencing_token == outcome.fencing_token,
                        )
                        .with_for_update()
                    )
                )
                .mappings()
                .one_or_none()
            )
            if current is None or (current["status"] != "reserved" and current["report"] != output):
                raise BudgetDenied("El informe no corresponde a una reserva activa")
            if current["status"] == "reserved":
                await connection.execute(
                    update(reservations)
                    .where(reservations.c.id == outcome.id)
                    .values(
                        status=outcome.status,
                        reported_tokens=total,
                        report=output,
                    )
                )
