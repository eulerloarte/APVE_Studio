import json
from functools import cache
from pathlib import Path
from typing import TypedDict, cast

from apve.shared_kernel.contracts import (
    CreativePlan,
    ProductionBrief,
    RegistrySnapshot,
    ResourceManifest,
    TemplateProfile,
)

from .template_parameters import define_template, instantiate_template
from .templates import template_manifests


class SeedData(TypedDict):
    snapshot: dict[str, object]
    resources: list[dict[str, object]]
    candidates: list[dict[str, object]]


@cache
def _seed() -> SeedData:
    path = Path(__file__).resolve().parent.parent / "builtin_resources.json"
    return cast(SeedData, json.loads(path.read_text(encoding="utf-8")))


@cache
def builtin_registry() -> tuple[RegistrySnapshot, tuple[ResourceManifest, ...]]:
    seed = _seed()
    snapshot = RegistrySnapshot.model_validate(seed["snapshot"])
    manifests = tuple(ResourceManifest.model_validate(resource) for resource in seed["resources"])
    catalog = {(resource.id, resource.version): resource.content_hash for resource in manifests}
    frozen = {
        (resource.resource_id, resource.version): resource.content_hash
        for resource in snapshot.resources
    }
    if (
        len(catalog) != len(manifests)
        or len(frozen) != len(snapshot.resources)
        or catalog != frozen
    ):
        raise ValueError("El catálogo canónico no corresponde al snapshot ejecutable")
    return snapshot, (*manifests, *template_manifests(manifests))


def project_template_profile(example: CreativePlan) -> TemplateProfile:
    return define_template(example, review_catalog()).profile


def create_project_template_plan(brief: ProductionBrief, example: CreativePlan) -> CreativePlan:
    manifests = review_catalog()
    return instantiate_template(brief, define_template(example, manifests), manifests)


@cache
def review_catalog() -> tuple[ResourceManifest, ...]:
    """Select manifests eligible for explicit review without seeding them as published."""
    return (
        *builtin_registry()[1],
        *(ResourceManifest.model_validate(resource) for resource in _seed()["candidates"]),
    )
