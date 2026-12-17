from datetime import UTC, datetime, timedelta

import pytest
from authorization import (
    Authorization,
    AuthorizationError,
    Ledger,
    VerifiedLimits,
    supplied_manifest,
)

_NOW = datetime(2026, 12, 14, tzinfo=UTC)


def _fixture() -> Authorization:
    return Authorization(
        authorized=True,
        benchmarkRunId="unit-test",
        allowedProviders=["CODEX_SDK"],
        maxProviderCalls=2,
        maxTotalTokens=225,
        allowPaidFallback=False,
        expiresAt=(_NOW + timedelta(minutes=1)).isoformat(),
    )


def test_rejects_time_provider_unknown_limits_and_paid_fallback() -> None:
    ledger = Ledger(_fixture(), "unit-test")
    limits = VerifiedLimits(max_input=100, max_output_including_reasoning=75)
    with pytest.raises(AuthorizationError, match="Proveedor"):
        ledger.reserve("CHATGPT", limits, _NOW)
    with pytest.raises(AuthorizationError, match="vigencia"):
        ledger.reserve("CODEX_SDK", limits, _NOW + timedelta(minutes=2))
    with pytest.raises(AuthorizationError, match="control verificable"):
        ledger.reserve("CODEX_SDK", None, _NOW)
    assert ledger.calls == 0
    with pytest.raises(AuthorizationError, match="contrato"):
        supplied_manifest('{"allowPaidFallback":true}')


def test_reserves_to_output_limit_and_stops_if_usage_is_unknown() -> None:
    ledger = Ledger(_fixture(), "unit-test")
    limits = VerifiedLimits(max_input=100, max_output_including_reasoning=75)
    ledger.reserve("CODEX_SDK", limits, _NOW)
    ledger.settle(80)
    with pytest.raises(AuthorizationError, match="reserva"):
        ledger.reserve("CODEX_SDK", limits, _NOW)
    ledger.reserve(
        "CODEX_SDK", VerifiedLimits(max_input=15, max_output_including_reasoning=50), _NOW
    )
    with pytest.raises(AuthorizationError, match="conciliar"):
        ledger.settle(None)
    with pytest.raises(AuthorizationError, match="control verificable"):
        ledger.reserve("CODEX_SDK", limits, _NOW)
