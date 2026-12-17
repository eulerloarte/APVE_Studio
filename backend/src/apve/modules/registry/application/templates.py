from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from apve.shared_kernel.contracts import CreativePlan, Dataset, ProductionBrief, ResourceManifest

from ..domain.catalog import RegistryError, digest
from .template_parameters import PARAMETRIC_VERSION, define_template, instantiate_template

_VERSION = "1.0.0"
_NARRATED_VERSION = "2.0.0"
_PRESET_FILES = {
    "template.technology": "technology-motion.json",
    "template.business": "business-automation.json",
    "template.data-story": "3d-data-storytelling.json",
}


@cache
def _narrated_plan(template_id: str) -> CreativePlan:
    here = Path(__file__).resolve()
    bundled = here.parents[1] / "narrated_templates"
    available = bundled if bundled.is_dir() else here.parents[5] / "examples" / "narrated-templates"
    plan = CreativePlan.model_validate_json((available / _PRESET_FILES[template_id]).read_bytes())
    if any(
        scene.template is None
        or scene.template.component_id != template_id
        or scene.template.version != _NARRATED_VERSION
        or not scene.narration
        for scene in plan.scenes
    ):
        raise RegistryError(f"El guion publicado de {template_id} no corresponde a sus escenas")
    return plan


@dataclass(frozen=True, slots=True)
class Template:
    id: str
    title: str
    tags: tuple[str, ...]
    requires_data: bool = False


_TEMPLATES = {
    item.id: item
    for item in (
        Template(
            "template.technology", "Tecnología y procesos", ("terminal", "tecnología", "proceso")
        ),
        Template(
            "template.business",
            "Automatización empresarial",
            ("oficina", "empresa", "automatización"),
        ),
        Template(
            "template.data-story",
            "Narrativa con datos",
            ("datos", "comparación", "gráfico", "estadística"),
            True,
        ),
    )
}


def template_manifests(components: tuple[ResourceManifest, ...]) -> tuple[ResourceManifest, ...]:
    legacy = tuple(
        ResourceManifest.model_validate(
            {
                "schemaVersion": _VERSION,
                "id": item.id,
                "version": _VERSION,
                "kind": "TEMPLATE",
                "status": "APPROVED",
                "description": item.title,
                "tags": list(item.tags),
                "capabilities": ["title", "comparison" if item.requires_data else "narrative"],
                "supportedActions": [],
                "supportedThemes": ["apve-dark"],
                "propsSchema": {
                    "type": "object",
                    "properties": {"datasetId": {"type": "string"}},
                    "required": ["datasetId"] if item.requires_data else [],
                    "additionalProperties": False,
                },
                "dependencies": [],
                "licenseRef": "APVE-ORIGINAL",
                "sourceAttribution": {"name": "APVE Generator"},
                "contentHash": digest(
                    [_VERSION, item.id, item.title, item.tags, item.requires_data]
                ),
                "renderCostClass": "HIGH" if item.id == "template.business" else "LOW",
                "validationStatus": "PASSED",
                "compatibility": {"minEngineVersion": _VERSION},
            }
        )
        for item in _TEMPLATES.values()
    )
    narrated = tuple(
        ResourceManifest.model_validate(
            manifest.wire()
            | {
                "version": _NARRATED_VERSION,
                "description": _narrated_plan(manifest.id).title,
                "contentHash": digest(_narrated_plan(manifest.id).wire()),
                "propsSchema": {"type": "object", "additionalProperties": False},
            }
        )
        for manifest in legacy
    )
    parametrized: list[ResourceManifest] = []
    for manifest in legacy:
        definition = define_template(_narrated_plan(manifest.id), components)
        profile = definition.profile.wire()
        parametrized.append(
            ResourceManifest.model_validate(
                manifest.wire()
                | {
                    "version": PARAMETRIC_VERSION,
                    "propsSchema": definition.profile.parameter_schema,
                    "templateProfile": profile,
                    "capabilities": definition.profile.capabilities,
                    "dependencies": [item.wire() for item in definition.dependencies],
                    "contentHash": digest(
                        [
                            PARAMETRIC_VERSION,
                            [scene.wire() for scene in definition.structure],
                            profile,
                        ]
                    ),
                }
            )
        )
    return (*legacy, *narrated, *parametrized)


def _short(text: str, maximum: int) -> str:
    compact = " ".join(text.split())
    if not compact:
        raise RegistryError("La plantilla requiere texto visible")
    return (compact[: maximum - 1].rstrip() + "…") if len(compact) > maximum else compact


def _pick(component: str, props: dict[str, object], role: str = "main") -> dict[str, object]:
    return {"id": role, "componentId": component, "version": _VERSION, "props": props}


def _chart(dataset: Dataset) -> dict[str, object]:
    numeric = next((column for column in dataset.columns if column.kind == "number"), None)
    category = next(
        (column for column in dataset.columns if column.kind in {"category", "date"}), None
    )
    if numeric is None or category is None:
        raise RegistryError("La plantilla de datos requiere una columna numérica y una categoría")
    if len(dataset.rows) > 8:
        raise RegistryError("Selecciona hasta ocho filas para esta plantilla de datos")
    points: list[dict[str, object]] = []
    for row in dataset.rows:
        label = row.get(category.key)
        value = row.get(numeric.key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > 1e9:
            raise RegistryError(f"Valor incorrecto en la columna {numeric.key}")
        if not isinstance(label, str) or not label.strip() or len(label) > 20:
            raise RegistryError(f"Etiqueta ausente o demasiado larga en {category.key}")
        points.append({"label": label, "value": value})
    source = dataset.source.name if dataset.source else None
    if source is None or not source.strip() or len(source) > 115:
        raise RegistryError(
            "La plantilla de datos requiere una fuente visible de hasta 115 caracteres"
        )
    if numeric.unit is None or len(numeric.unit) > 30:
        raise RegistryError("La plantilla de datos requiere una unidad de hasta 30 caracteres")
    return _pick(
        "data.bar-chart",
        {
            "title": _short(dataset.title, 70),
            "unit": numeric.unit,
            "source": source,
            "data": points,
        },
    )


def _sequence(brief: ProductionBrief, template: Template) -> list[dict[str, object]]:
    heading = _pick(
        "typography.animated-title",
        {"text": _short(brief.topic, 118), "kicker": template.title},
        "title",
    )
    topic = _short(brief.topic, 70)
    close = _pick(
        "interface.information-card",
        {
            "title": "Para recordar",
            "items": [{"label": topic, "detail": _short(brief.objective, 115)}],
        },
    )
    if template.requires_data:
        if not brief.datasets:
            raise RegistryError("La plantilla seleccionada requiere un dataset con fuente y unidad")
        center = _chart(brief.datasets[0])
    elif template.id == "template.business":
        center = _pick("environment.office", {"seed": 48, "lighting": "day"})
    else:
        center = _pick(
            "interface.terminal",
            {
                "title": "Proceso",
                "lines": [f"> {_short(brief.topic, 92)}", _short(brief.objective, 96)],
            },
        )
    return [heading, center, close]


def create_template_plan(brief: ProductionBrief, template_id: str | None = None) -> CreativePlan:
    selection = (
        template_id
        or (brief.template.component_id if brief.template else None)
        or "template.technology"
    )
    template = _TEMPLATES.get(selection)
    requested_version = (
        brief.template.version
        if brief.template is not None
        else _NARRATED_VERSION
        if brief.audio_mode == "generated" and not brief.script
        else _VERSION
    )
    if template is None or requested_version not in {
        _VERSION,
        _NARRATED_VERSION,
        PARAMETRIC_VERSION,
    }:
        raise RegistryError(f"Plantilla o versión no disponible: {selection}")
    if requested_version == PARAMETRIC_VERSION:
        from .seed import builtin_registry

        components = builtin_registry()[1]
        return instantiate_template(
            brief, define_template(_narrated_plan(selection), components), components
        )
    if brief.visual_style and brief.visual_style != "apve-dark":
        raise RegistryError(f"La plantilla no admite el estilo {brief.visual_style}")
    if requested_version == _NARRATED_VERSION:
        return create_narrated_plan(brief, selection)

    scenes: list[dict[str, object]] = []
    duration = brief.target_duration_seconds / 3
    purposes: tuple[Literal["hook", "exposition", "closing"], ...] = (
        "hook",
        "exposition",
        "closing",
    )
    for index, (layer, purpose) in enumerate(
        zip(_sequence(brief, template), purposes, strict=True)
    ):
        scene: dict[str, object] = {
            "id": f"scene-{index + 1}",
            "narrativePurpose": purpose,
            "strategy": "template",
            "targetDurationSeconds": duration,
            "layers": [layer],
            "template": {"componentId": template.id, "version": _VERSION},
        }
        if index == 0 and brief.script:
            scene["narration"] = brief.script
        if index == 1 and template.requires_data and brief.datasets:
            scene["datasetIds"] = [brief.datasets[0].id]
        if brief.target_duration_seconds >= 12 and index > 0:
            scene["transition"] = {"kind": "fade", "durationInFrames": 8}
        scenes.append(scene)
    return CreativePlan.model_validate(
        {
            "schemaVersion": _VERSION,
            "title": brief.topic,
            "narrative": brief.objective,
            "scenes": scenes,
            "datasets": [item.wire() for item in brief.datasets or ()],
        }
    )


def create_narrated_plan(brief: ProductionBrief, selection: str) -> CreativePlan:
    plan = _narrated_plan(selection)
    original_script = "\n".join(scene.narration or "" for scene in plan.scenes)
    ratio = brief.target_duration_seconds / sum(
        scene.target_duration_seconds for scene in plan.scenes
    )
    substitute_script = bool(
        brief.script and " ".join(brief.script.split()) != " ".join(original_script.split())
    )
    scenes: list[dict[str, object]] = []
    for index, scene in enumerate(plan.scenes):
        wire = scene.wire()
        duration = scene.target_duration_seconds * ratio
        wire["targetDurationSeconds"] = duration
        if scene.transition is not None:
            max_frames = max(0, round(duration * 30) - 1)
            if max_frames == 0:
                wire["transition"] = {"kind": "cut", "durationInFrames": 0}
            elif scene.transition.duration_in_frames > max_frames:
                wire["transition"] = scene.transition.wire() | {"durationInFrames": max_frames}
        if substitute_script:
            if index == 0:
                wire["narration"] = brief.script
            else:
                wire.pop("narration", None)
        scenes.append(wire)
    return CreativePlan.model_validate(plan.wire() | {"scenes": scenes})
