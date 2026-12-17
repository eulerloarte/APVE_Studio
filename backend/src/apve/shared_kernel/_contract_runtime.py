from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import ClassVar, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from pydantic import BaseModel, ConfigDict, JsonValue, model_validator
from referencing import Registry, Resource
from referencing.jsonschema import Schema as ReferencingSchema

type Schema = dict[str, object]

_SCHEMAS = cast(
    dict[str, Schema],
    json.loads(Path(__file__).with_name("_contract_schemas.json").read_text(encoding="utf-8")),
)
_REGISTRY = Registry[ReferencingSchema]().with_resources(
    (cast(str, schema["$id"]), Resource[ReferencingSchema].from_contents(schema))
    for schema in _SCHEMAS.values()
)


@cache
def _validator(ref: str) -> Validator:
    return Draft202012Validator(
        {"$ref": ref}, registry=_REGISTRY, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def validate_ref(ref: str, value: object) -> None:
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("Contract input must be a finite JSON value") from None

    try:
        _validator(ref).validate(cast(JsonValue, value))
    except ValidationError as error:
        raise ValueError(f"{error.json_path}: {error.message}") from error


def validate_contract(name: str, value: object) -> None:
    schema = _SCHEMAS.get(name)
    if name == "common" or schema is None:
        raise ValueError(f"Unknown APVE contract: {name}")
    validate_ref(cast(str, schema["$id"]), value)


class ContractModel(BaseModel):
    """Generated wire structures use the canonical schema before Pydantic creates fields."""

    schema_ref: ClassVar[str]
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def verify_wire_contract(cls, value: object) -> object:
        validate_ref(cls.schema_ref, value)
        return value

    def wire(self) -> dict[str, object]:
        return self.model_dump(mode="json", by_alias=True, exclude_unset=True)
