from dataclasses import asdict, dataclass

from apve.shared_kernel.contracts import ProductionBrief


class BudgetDenied(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Budget:
    max_calls: int
    max_repairs: int
    target_tokens: int
    max_candidates: int
    max_context_tokens: int
    max_seconds: int
    max_concurrency: int
    allow_asset_extension: bool

    def values(self) -> dict[str, int | bool]:
        return asdict(self)


def creative_budget(brief: ProductionBrief) -> Budget:
    if brief.mode not in {"ASSISTED", "AUTOMATIC"}:
        raise BudgetDenied("Este modo produce el plan sin llamadas creativas")
    if brief.budget is not None:
        configured = brief.budget
        return Budget(
            configured.max_calls,
            configured.max_repairs,
            configured.target_tokens,
            configured.max_candidates,
            configured.max_context_tokens,
            configured.max_seconds,
            configured.max_concurrency,
            configured.allow_asset_extension,
        )
    if brief.mode == "ASSISTED":
        if brief.creative_settings is not None:
            return Budget(3, 1, 24000, 12, 14000, 360, 1, False)
        return Budget(2, 1, 8000, 12, 7500, 240, 1, False)
    return Budget(3, 1, 25000, 12, 16000, 360, 1, False)
