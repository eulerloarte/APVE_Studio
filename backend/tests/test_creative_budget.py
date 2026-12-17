import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from apve.infrastructure.database.connection import runtime_engine
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.intelligence.public import (
    BudgetDenied,
    CreativeBudgetStore,
    ReservationRequest,
    RunOutcome,
    creative_budget,
)
from apve.modules.production.public import (
    ProductionCreate,
    ProductionStore,
    StartRequest,
    WorkerLease,
)
from apve.modules.projects.public import ProjectCreate, ProjectStore
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import ProductionBrief


def _brief(mode: str = "ASSISTED", **overrides: object) -> ProductionBrief:
    return ProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "topic": "Automatización industrial",
            "objective": "Explicar el flujo",
            "audience": "Operadores",
            "language": "es-PE",
            "targetDurationSeconds": 70,
            "mode": mode,
            **overrides,
        }
    )


def test_creative_defaults_and_no_provider_for_manual_or_template() -> None:
    assert creative_budget(_brief()).max_calls == 2
    assert creative_budget(_brief("AUTOMATIC")).target_tokens == 25000
    for mode in ("MANUAL", "TEMPLATE"):
        with pytest.raises(BudgetDenied):
            creative_budget(_brief(mode))


@pytest.mark.integration
def test_concurrent_call_reservations_and_telemetry(tmp_path: Path) -> None:
    url = os.environ.get("APVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("APVE_TEST_DATABASE_URL must point to an isolated migrated database")
    asyncio.run(_budget_test(url, tmp_path), loop_factory=asyncio.SelectorEventLoop)


async def _budget_test(url: str, tmp_path: Path) -> None:
    engine = runtime_engine(url)
    try:
        production = ProductionStore(engine, LocalStorage(tmp_path), create_template_plan)
        project = await ProjectStore(engine).create(
            ProjectCreate(name="Presupuesto creativo de prueba")
        )
        brief = _brief(
            budget={
                "maxCalls": 2,
                "maxRepairs": 1,
                "targetTokens": 4000,
                "maxCandidates": 6,
                "maxContextTokens": 2000,
                "maxSeconds": 90,
                "maxConcurrency": 1,
                "allowAssetExtension": False,
            }
        )
        record = await production.create(
            ProductionCreate.model_validate({"projectId": project.id, "brief": brief.wire()})
        )
        await production.start(
            record.id,
            str(uuid4()),
            request=StartRequest(action="generate", expectedVersion=record.version),
        )
        async with engine.connect() as connection:
            job = await connection.scalar(
                text("SELECT id FROM production.jobs WHERE production_id = :id"), {"id": record.id}
            )
        assert isinstance(job, str)
        lease = await production.lease(job, WorkerLease(workerId="creative-budget-test", attempt=1))
        authorized_id, authorized_brief = await production.authorize_creative(
            job, lease.fencing_token
        )
        assert authorized_id == record.id
        store = CreativeBudgetStore(engine)

        def request(operation: str, *, estimate: bool = False) -> ReservationRequest:
            return ReservationRequest.model_validate(
                {
                    "id": str(uuid4()),
                    "fencingToken": lease.fencing_token,
                    "operation": operation,
                    **({"contextTokens": 700} if estimate else {}),
                    "candidateCount": 4,
                }
            )

        first, second = request("plan", estimate=True), request("plan", estimate=True)
        results = await asyncio.gather(
            *(
                store.reserve(authorized_id, authorized_brief, job, item)
                for item in (first, second)
            ),
            return_exceptions=True,
        )
        assert sum(isinstance(result, BudgetDenied) for result in results) == 1
        granted = first if not isinstance(results[0], BaseException) else second
        existing = await store.reserve(authorized_id, authorized_brief, job, granted)
        assert existing.id == granted.id
        outcome = RunOutcome.model_validate(
            {
                "id": granted.id,
                "durationMs": 300,
                "fencingToken": lease.fencing_token,
                "status": "succeeded",
                "inputTokens": 800,
                "cachedInputTokens": 30,
                "outputTokens": 3500,
                "sessionId": "fixture-session",
                "model": None,
            }
        )
        await store.report(job, outcome)
        await store.report(job, outcome)
        repair = await store.reserve(authorized_id, authorized_brief, job, request("repair"))
        assert repair.id != existing.id
        async with engine.connect() as connection:
            usage = (
                await connection.execute(
                    text(
                        "SELECT context_tokens, reported_tokens FROM intelligence.budget_reservations WHERE id = :id"
                    ),
                    {"id": repair.id},
                )
            ).one()
            assert usage == (None, None)
        await store.report(job, outcome.model_copy(update={"id": repair.id}))
        with pytest.raises(BudgetDenied, match="Límite"):
            await store.reserve(authorized_id, authorized_brief, job, request("plan"))
        await production.cancel(record.id, str(uuid4()))
    finally:
        await engine.dispose()
