import json
from pathlib import Path
from typing import TypedDict, cast

import pytest
from pydantic import ValidationError

from apve.modules.production.public import ProductionCreate, StartRequest
from apve.shared_kernel.contracts import CONTRACT_MODELS, ProductionBrief, validate_contract


class Fixture(TypedDict):
    contract: str
    label: str
    valid: bool
    value: dict[str, object]


_FIXTURES = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
_VALID = cast(list[Fixture], json.loads((_FIXTURES / "valid.json").read_text(encoding="utf-8")))
_INVALID = cast(list[Fixture], json.loads((_FIXTURES / "invalid.json").read_text(encoding="utf-8")))


def test_all_contracts_have_positive_and_negative_examples():
    assert {case["contract"] for case in _VALID} == CONTRACT_MODELS.keys()
    assert {case["contract"] for case in _INVALID} == CONTRACT_MODELS.keys()


def test_historical_brief_is_readable_and_new_automatic_briefs_are_rejected() -> None:
    baseline = next(case["value"] for case in _VALID if case["contract"] == "production-brief")
    historical = {**baseline, "mode": "AUTOMATIC"}
    assert ProductionBrief.model_validate(historical).wire() == historical
    with pytest.raises(ValidationError):
        ProductionCreate.model_validate({"projectId": "example", "brief": historical})


def test_approval_requires_a_pinned_plan_version() -> None:
    with pytest.raises(ValidationError, match="versión vigente"):
        StartRequest.model_validate({"action": "approve", "expectedVersion": 2})


@pytest.mark.parametrize(
    "case", _VALID + _INVALID, ids=lambda case: f"{case['contract']}/{case['label']}"
)
def test_canonical_contract_and_model_agree(case: Fixture):
    name = case["contract"]
    value = case["value"]
    model = CONTRACT_MODELS[name]
    if case["valid"]:
        validate_contract(name, value)
        assert model.model_validate(value).wire() == value
    else:
        with pytest.raises(ValueError):
            validate_contract(name, value)
        with pytest.raises(ValidationError):
            model.model_validate(value)
