from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Iterable, Literal

from apve.shared_kernel.contracts import (
    QualityReport,
    RegistrySnapshot,
    ResourceManifest,
    SceneRequirement,
)


class RegistryError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ApprovalEvidence:
    reviewer: str
    license_ref: str
    report_sha256: str
    report: QualityReport

    def validate(self, manifest: ResourceManifest) -> None:
        if not self.reviewer.strip() or len(self.reviewer) > 160:
            raise RegistryError("Identifica a la persona que aprobó el recurso")
        if re.fullmatch(r"[a-f0-9]{64}", self.report_sha256) is None:
            raise RegistryError("La evidencia visual requiere una huella SHA-256")
        if self.license_ref != manifest.license_ref:
            raise RegistryError("La licencia revisada no corresponde a la versión publicada")
        measurements = self.report.measurements or {}
        identities = {
            "resourceId": manifest.id,
            "resourceVersion": manifest.version,
            "resourceContentHash": manifest.content_hash,
        }
        if (
            self.report.status != "passed"
            or any(finding.severity in {"error", "critical"} for finding in self.report.findings)
            or any(measurements.get(key) != expected for key, expected in identities.items())
        ):
            raise RegistryError("El reporte visual aprobado debe identificar esta versión y huella")

    def wire(self) -> dict[str, object]:
        return {
            "reviewer": self.reviewer,
            "licenseRef": self.license_ref,
            "qualityReportSha256": self.report_sha256,
            "qualityReport": self.report.wire(),
        }


type ResourceKey = tuple[str, str]
type Strategy = Literal["template", "composition", "asset-extension", "unavailable"]

_COST = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


def digest(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalized_text(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    clean = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", clean))


def resource_key(manifest: ResourceManifest) -> ResourceKey:
    return manifest.id, manifest.version


def snapshot_for(manifests: Iterable[ResourceManifest]) -> RegistrySnapshot:
    collected: dict[ResourceKey, str] = {}
    for manifest in manifests:
        if manifest.status != "APPROVED" or manifest.validation_status != "PASSED":
            raise RegistryError(f"Recurso fuera del catálogo aprobado: {manifest.id}")
        if resource_key(manifest) in collected:
            raise RegistryError(
                f"Versión duplicada en el snapshot: {manifest.id}@{manifest.version}"
            )
        collected[resource_key(manifest)] = manifest.content_hash

    resources = [
        {"resourceId": identifier, "version": version, "contentHash": content_hash}
        for (identifier, version), content_hash in sorted(collected.items())
    ]
    return RegistrySnapshot.model_validate(
        {
            "schemaVersion": "1.0.0",
            "id": f"registry-{digest(resources)}",
            "createdAt": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "resources": resources,
        }
    )


@dataclass(frozen=True, slots=True)
class RoutingPolicy:
    licenses: frozenset[str] = frozenset({"APVE-ORIGINAL"})
    available: frozenset[ResourceKey] | None = None
    version: str | None = None
    engine_version: str = "1.0.0"
    max_cost: Literal["LOW", "MEDIUM", "HIGH"] = "HIGH"
    min_duration: float = 0.05
    max_duration: float = 3600.0
    supported_constraints: frozenset[str] = frozenset()
    allow_asset_extension: bool = False


@dataclass(frozen=True, slots=True)
class RouteChoice:
    strategy: Strategy
    versions: tuple[ResourceKey, ...] = ()
    missing: tuple[str, ...] = ()


def _version_tuple(version: object) -> tuple[int, ...]:
    if not isinstance(version, str):
        return ()
    return tuple(int(part) for part in re.split(r"[-+]", version, maxsplit=1)[0].split("."))


def policy_allows(manifest: ResourceManifest, theme: str | None, policy: RoutingPolicy) -> bool:
    required = _version_tuple(manifest.compatibility.get("minEngineVersion"))
    maximum = _version_tuple(manifest.compatibility.get("maxEngineVersion"))
    engine = _version_tuple(policy.engine_version)
    return (
        manifest.status == "APPROVED"
        and manifest.validation_status == "PASSED"
        and manifest.license_ref in policy.licenses
        and (policy.available is None or resource_key(manifest) in policy.available)
        and (policy.version is None or manifest.version == policy.version)
        and (theme is None or theme in manifest.supported_themes)
        and (not required or engine >= required)
        and (not maximum or engine <= maximum)
        and _COST[manifest.render_cost_class] <= _COST[policy.max_cost]
    )


def _tokens(values: Iterable[str]) -> set[str]:
    return {token for value in values for token in normalized_text(value).split()}


def _coverage(manifest: ResourceManifest) -> set[str]:
    return _tokens([manifest.id, manifest.description, *manifest.tags, *manifest.capabilities])


def route_scene(
    requirement: SceneRequirement,
    manifests: Iterable[ResourceManifest],
    policy: RoutingPolicy,
) -> RouteChoice:
    unavailable: Strategy = "asset-extension" if policy.allow_asset_extension else "unavailable"
    if not policy.min_duration <= requirement.target_duration_seconds <= policy.max_duration:
        return RouteChoice(unavailable, missing=("duration",))
    constraints = set(requirement.constraints or ()) - policy.supported_constraints
    if constraints:
        return RouteChoice(unavailable, missing=tuple(sorted(constraints)))

    concepts = _tokens(requirement.concepts)
    actions = set(requirement.required_actions or ())
    candidates = [
        manifest
        for manifest in manifests
        if policy_allows(manifest, requirement.theme, policy)
        and (
            requirement.render_cost_limit is None
            or _COST[manifest.render_cost_class] <= _COST[requirement.render_cost_limit]
        )
    ]

    def rank(manifest: ResourceManifest) -> tuple[int, int, int, int, str, str]:
        return (
            -len(concepts & _coverage(manifest)),
            -len(actions.intersection(manifest.supported_actions)),
            -len(concepts & _tokens((manifest.id.rsplit(".", 1)[-1],))),
            _COST[manifest.render_cost_class],
            manifest.id,
            manifest.version,
        )

    candidates.sort(key=rank)
    for manifest in candidates:
        if (
            manifest.kind == "TEMPLATE"
            and concepts <= _coverage(manifest)
            and actions.issubset(manifest.supported_actions)
        ):
            return RouteChoice("template", (resource_key(manifest),))

    chosen: list[ResourceKey] = []
    remaining = [manifest for manifest in candidates if manifest.kind == "COMPONENT"]
    while remaining and (concepts or actions or not chosen):
        manifest = min(remaining, key=rank)
        covered = concepts & _coverage(manifest)
        supported = actions.intersection(manifest.supported_actions)
        if not covered and not supported and (concepts or actions):
            break
        chosen.append(resource_key(manifest))
        concepts -= covered
        actions -= supported
        remaining.remove(manifest)
    if chosen and not concepts and not actions:
        return RouteChoice("composition", tuple(chosen))

    return RouteChoice(unavailable, missing=tuple(sorted(concepts | actions)))


def route_cinematic_slot(
    requirement: SceneRequirement,
    capabilities: frozenset[str],
    manifests: Iterable[ResourceManifest],
    policy: RoutingPolicy,
) -> tuple[ResourceKey, ...]:
    """Use the existing ranking on candidates that satisfy a complete slot."""
    resources = {resource_key(item): item for item in manifests}

    def available(key: ResourceKey, path: frozenset[ResourceKey]) -> bool:
        item = resources.get(key)
        return (
            key not in path
            and item is not None
            and policy_allows(item, None, policy)
            and all(
                available((dep.component_id, dep.version), path | {key})
                for dep in item.dependencies
            )
        )

    actions = set(requirement.required_actions or ())
    eligible = [
        item
        for key, item in sorted(resources.items())
        if item.kind == "COMPONENT"
        and capabilities <= set(item.capabilities)
        and actions <= set(item.supported_actions)
        and available(key, frozenset())
        and policy_allows(item, requirement.theme, policy)
        and (
            requirement.render_cost_limit is None
            or _COST[item.render_cost_class] <= _COST[requirement.render_cost_limit]
        )
    ]
    preferred = route_scene(requirement, eligible, policy)
    if preferred.strategy != "composition":
        return ()
    return (
        *preferred.versions,
        *(resource_key(item) for item in eligible if resource_key(item) not in preferred.versions),
    )
