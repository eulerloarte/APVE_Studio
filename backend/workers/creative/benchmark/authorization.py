"""Fail-closed authorization and budget accounting for a future live benchmark adapter."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveInt, ValidationError


class AuthorizationError(ValueError):
    pass


class Authorization(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    authorized: bool
    benchmarkRunId: str | None
    allowedProviders: list[Literal["CODEX_SDK", "CHATGPT"]]
    maxProviderCalls: int
    maxTotalTokens: int
    allowPaidFallback: Literal[False]
    expiresAt: str | None

    def check(self, run_id: str, provider: str, now: datetime) -> None:
        if not self.authorized or self.benchmarkRunId != run_id or not run_id:
            raise AuthorizationError("No hay autorización para el identificador de esta ejecución.")
        if (
            provider not in self.allowedProviders
            or self.maxProviderCalls < 1
            or self.maxTotalTokens < 1
        ):
            raise AuthorizationError("Proveedor o presupuesto fuera de la autorización.")
        try:
            expiry = datetime.fromisoformat(self.expiresAt) if self.expiresAt else None
        except ValueError:
            expiry = None
        if (
            expiry is None
            or expiry.tzinfo is None
            or now.tzinfo is None
            or expiry <= now.astimezone(UTC)
        ):
            raise AuthorizationError("La autorización carece de vigencia verificable.")


class VerifiedLimits(BaseModel):
    model_config = ConfigDict(strict=True)
    max_input: PositiveInt
    max_output_including_reasoning: PositiveInt


class Ledger:
    def __init__(self, authorization: Authorization, run_id: str) -> None:
        self.authorization = authorization
        self.run_id = run_id
        self.calls = 0
        self.reported_tokens = 0
        self.reserved: int | None = None
        self.halted = False

    def reserve(self, provider: str, limits: VerifiedLimits | None, now: datetime) -> None:
        self.authorization.check(self.run_id, provider, now)
        if self.halted or self.reserved is not None or limits is None:
            raise AuthorizationError(
                "No hay control verificable del consumo o hay una llamada pendiente."
            )
        requested = limits.max_input + limits.max_output_including_reasoning
        if (
            self.calls >= self.authorization.maxProviderCalls
            or self.reported_tokens + requested > self.authorization.maxTotalTokens
        ):
            raise AuthorizationError(
                "La reserva de entrada y salida excede el presupuesto restante."
            )
        self.calls += 1
        self.reserved = requested

    def settle(self, total_including_reasoning: int | None) -> None:
        reserved = self.reserved
        if (
            reserved is None
            or type(total_including_reasoning) is not int
            or not 0 <= total_including_reasoning <= reserved
        ):
            self.halted = True
            raise AuthorizationError(
                "El recibo no permite conciliar la reserva; ejecución detenida."
            )
        self.reported_tokens += total_including_reasoning
        self.reserved = None


def supplied_manifest(document: str) -> Authorization:
    try:
        return Authorization.model_validate_json(document)
    except ValidationError:
        raise AuthorizationError(
            "El manifiesto suministrado no cumple el contrato CP-05."
        ) from None
