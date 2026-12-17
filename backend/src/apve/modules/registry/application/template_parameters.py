from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue

from apve.shared_kernel.contracts import (
    ComponentReference,
    ComponentSelection,
    CreativePlan,
    CreativeScene,
    Dataset,
    JsonObject,
    ProductionBrief,
    ResourceManifest,
    TemplateProfile,
)

from ..domain.catalog import RegistryError

PARAMETRIC_VERSION = "3.0.0"
_CAMERAS = ("camera.orbit", "camera.dolly-forward", "camera.pan", "camera.zoom", "camera.fixed")
_VISUAL_DEFAULTS = frozenset({"align", "seed", "lighting", "action", "level"})
_DATA_FIELDS = frozenset({"data", "values", "labels", "value", "unit", "source", "synthetic"})
_INDICATORS = frozenset({"data.kpi-widget", "data.animated-counter"})


@dataclass(frozen=True)
class TemplateDefinition:
    structure: tuple[CreativeScene, ...]
    profile: TemplateProfile
    dependencies: tuple[ComponentReference, ...]


def _selections(scene: CreativeScene) -> list[ComponentSelection]:
    return [*([scene.environment] if scene.environment else []), *scene.layers]


def _object(value: JsonValue) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _literal_schema(schema: JsonObject) -> JsonObject:
    result = dict(schema)
    if result.get("type") == "string":
        result.setdefault("pattern", r"\S")
    if isinstance(items := result.get("items"), dict):
        result["items"] = _literal_schema(items)
    if isinstance(properties := result.get("properties"), dict):
        result["properties"] = {
            name: _literal_schema(_object(prop)) for name, prop in properties.items()
        }
    return result


def _layers(manifests: Iterable[ResourceManifest]) -> dict[str, ResourceManifest]:
    return {
        f"{item.id}@{item.version}": item
        for item in manifests
        if item.kind == "COMPONENT"
        and item.status == "APPROVED"
        and item.validation_status == "PASSED"
    }


def _resource(
    selection: ComponentSelection, catalog: dict[str, ResourceManifest]
) -> ResourceManifest:
    manifest = catalog.get(f"{selection.component_id}@{selection.version}")
    if manifest is None:
        raise RegistryError(
            f"Componente sin versión ejecutable aprobada: {selection.component_id}@{selection.version}."
        )
    return manifest


def define_template(
    example: CreativePlan, manifests: Iterable[ResourceManifest]
) -> TemplateDefinition:
    if len({scene.id for scene in example.scenes}) != len(example.scenes):
        raise RegistryError("La plantilla contiene identificadores de escena duplicados.")
    catalog = _layers(manifests)
    structure: list[CreativeScene] = []
    parameters: JsonObject = {}
    required: list[str] = []
    substitutable: list[str] = []
    capabilities: set[str] = set()
    dependencies: dict[str, ComponentReference] = {}
    dataset_kinds: set[str] = set()

    for index, source in enumerate(example.scenes, 1):
        prefix = f"s{index}"
        caption = f"Escena {index} · {source.id}"
        selections = _selections(source)
        if source.anchors or source.strategy == "asset-extension" or not selections:
            raise RegistryError(
                f"{caption} requiere capas renderizables y anclas independientes del guion anterior."
            )
        if len(
            {layer.id or f"layer-{position}" for position, layer in enumerate(selections, 1)}
        ) != len(selections):
            raise RegistryError(f"{caption} contiene identificadores de capa duplicados.")
        if source.camera and (
            source.camera.preset not in _CAMERAS
            or any(
                not isinstance(value, (int, float, bool))
                for value in (source.camera.parameters or {}).values()
            )
        ):
            raise RegistryError(
                f"{caption} contiene parámetros de cámara que no se pueden reutilizar."
            )
        parameters[f"{prefix}.narration"] = {
            "type": "string",
            "minLength": 1,
            "maxLength": 16384,
            "title": f"{caption} · Narración literal",
        }
        if source.camera:
            parameters[f"{prefix}.camera"] = {
                "type": "string",
                "enum": list(_CAMERAS),
                "default": source.camera.preset,
                "title": f"{caption} · Cámara",
            }

        layers: list[ComponentSelection] = []
        for position, layer in enumerate(selections, 1):
            manifest = _resource(layer, catalog)
            base = f"{prefix}.l{position}"
            label = f"{caption} · {layer.id or manifest.id}"
            key = f"{manifest.id}@{manifest.version}"
            dependencies[key] = ComponentReference(
                componentId=manifest.id, version=manifest.version
            )
            capabilities.update(manifest.capabilities)
            schemas = _object(manifest.props_schema.get("properties"))
            needs_data = manifest.id.startswith("data.") or (
                {"values", "labels", "unit", "source"} <= schemas.keys()
                and bool(layer.props.keys() & {"dataset", "values", "labels"})
            )
            if needs_data:
                dataset_kinds.add(manifest.id)
            fixed_actions = layer.actions or []
            if any(
                action.id not in manifest.supported_actions
                or any(
                    not isinstance(value, (int, float, bool))
                    for value in (action.parameters or {}).values()
                )
                for action in fixed_actions
            ):
                raise RegistryError(
                    f"{label} contiene parámetros de animación que dependen de contenido anterior."
                )

            family = manifest.id.split(".", 1)[0]
            if family in {"character", "environment", "object"}:
                variants = sorted(
                    choice
                    for choice, item in catalog.items()
                    if item.id.startswith(f"{family}.")
                    and item.props_schema == manifest.props_schema
                    and set(item.capabilities) == set(manifest.capabilities)
                    and all(action.id in item.supported_actions for action in fixed_actions)
                )
                if len(variants) > 1:
                    name = f"{base}.resource"
                    parameters[name] = {
                        "type": "string",
                        "enum": [*variants],
                        "default": key,
                        "title": f"{label} · Recurso",
                    }
                    substitutable.append(name)

            data_keys: frozenset[str] = (
                _DATA_FIELDS | {"label", "title"}
                if needs_data
                else (_DATA_FIELDS if "values" in schemas else frozenset())
            )
            required_props = cast(list[str], manifest.props_schema.get("required") or [])
            for name, prop in schemas.items():
                if name in data_keys:
                    continue
                schema = _literal_schema(_object(prop))
                param = f"{base}.{name}"
                parameters[param] = field = {**schema, "title": f"{label} · {name}"}
                if name in _VISUAL_DEFAULTS and name in layer.props:
                    field["default"] = layer.props[name]
                elif name in {"text", "title"} and schema.get("type") == "string":
                    field["description"] = "Si se deja vacío, se usa el tema de la producción."
                elif name in required_props:
                    required.append(param)
            layers.append(
                layer.model_copy(update={"props": {"dataset": True} if needs_data else {}})
            )

        structure.append(
            source.model_copy(
                update={
                    "narrative_purpose": f"Escena {index}",
                    "strategy": "template",
                    "narration": None,
                    "dataset_ids": None,
                    "anchors": None,
                    "environment": layers[0] if source.environment else None,
                    "layers": layers[1:] if source.environment else layers,
                }
            )
        )

    inputs = ["literal", "script-segments"]
    restrictions = [
        "Usa textos literales y un segmento de narración por escena. Para interpretar instrucciones, elige Asistido.",
        "La duración total conserva las proporciones de las escenas. Los recursos se limitan a las versiones autorizadas.",
    ]
    if dataset_kinds:
        inputs.append("dataset")
        restrictions.append(
            "Aporta una tabla. La fuente y la unidad se toman de la tabla y de la columna numérica."
        )
        for name, label, applicable in (
            ("valueColumn", "Clave de columna numérica", True),
            ("labelColumn", "Clave de columna de etiquetas", bool(dataset_kinds - _INDICATORS)),
            (
                "xColumn",
                "Clave de columna numérica para el eje X",
                "data.scatter-plot" in dataset_kinds,
            ),
        ):
            if applicable:
                parameters[name] = {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 128,
                    "title": label,
                }
                required.append(name)
        if dataset_kinds & _INDICATORS:
            parameters["indicatorRow"] = {
                "type": "integer",
                "minimum": 1,
                "default": 1,
                "title": "Fila para los indicadores",
            }
    if len(parameters) > 500:
        raise RegistryError("La plantilla supera los 500 parámetros declarables.")
    profile = TemplateProfile.model_validate(
        {
            "acceptedInputs": inputs,
            "parameterSchema": {
                "type": "object",
                "properties": parameters,
                "required": required,
                "additionalProperties": False,
            },
            "styleProfile": "APVE oscuro · tipografía, materiales e iluminación de los recursos versionados",
            "fixed": [
                "Escenas y capas",
                "Identidad visual base",
                "Proporciones y transiciones",
                "Relaciones y tiempos de animación",
            ],
            "substitutable": substitutable,
            "capabilities": sorted(capabilities),
            "restrictions": restrictions,
        }
    )
    return TemplateDefinition(
        tuple(structure), profile, tuple(dependencies[key] for key in sorted(dependencies))
    )


def _validate(label: str, value: JsonValue, schema: JsonObject) -> None:
    if isinstance(value, str) and not value.strip():
        raise RegistryError(f"{label}: el valor está vacío.")
    try:
        cast(Validator, Draft202012Validator(schema)).validate(value)
    except ValidationError as error:
        path = ".".join(map(str, error.absolute_path))
        raise RegistryError(f"{label}{f' · {path}' if path else ''}: {error.message}.") from error


def _chart(dataset: Dataset, parameters: JsonObject, resource: str) -> JsonObject:
    value_key = cast(str, parameters["valueColumn"])
    column = next(
        (item for item in dataset.columns if item.key == value_key and item.kind == "number"), None
    )
    if not column or not column.unit or not column.unit.strip():
        raise RegistryError(f"Columna {value_key}: indica una columna numérica con unidad.")
    if dataset.source is None or not dataset.source.name.strip() or not dataset.rows:
        raise RegistryError("La tabla requiere una fuente visible y al menos una fila.")
    attribution: JsonObject = {"unit": column.unit, "source": dataset.source.name}
    if resource in _INDICATORS:
        position = int(cast(int, parameters.get("indicatorRow", 1))) - 1
        if position >= len(dataset.rows):
            raise RegistryError("La fila seleccionada para el indicador no existe.")
        return {
            **attribution,
            "label": column.label,
            "value": dataset.rows[position].get(value_key),
        }

    label_key = cast(str, parameters["labelColumn"])
    if not any(item.key == label_key for item in dataset.columns):
        raise RegistryError(f"La columna de etiquetas {label_key} no existe.")
    labels: list[JsonValue] = []
    values: list[JsonValue] = []
    for row in dataset.rows:
        label = row.get(label_key)
        if (
            not isinstance(label, (str, int, float))
            or isinstance(label, bool)
            or not str(label).strip()
        ):
            raise RegistryError(f"La columna {label_key} contiene una etiqueta vacía o inválida.")
        labels.append(str(label))
        values.append(row.get(value_key))
    if len(set(cast(list[str], labels))) != len(labels):
        raise RegistryError(f"La columna {label_key} contiene etiquetas duplicadas.")
    if resource in {"data.bar-chart-3d", "data.data-driven-building"} or not resource.startswith(
        "data."
    ):
        return {**attribution, "values": values, "labels": labels}
    points: list[JsonValue] = [
        {"label": label, "value": value} for label, value in zip(labels, values, strict=True)
    ]
    if resource == "data.scatter-plot":
        x_key = cast(str, parameters["xColumn"])
        if not any(item.key == x_key and item.kind == "number" for item in dataset.columns):
            raise RegistryError(f"El eje X requiere una columna numérica: {x_key}.")
        for point, row in zip(points, dataset.rows, strict=True):
            _object(point)["x"] = row.get(x_key)
    return {**attribution, "title": dataset.title, "data": points}


def instantiate_template(
    brief: ProductionBrief,
    definition: TemplateDefinition,
    manifests: Iterable[ResourceManifest],
) -> CreativePlan:
    if brief.template is None:
        raise RegistryError("Selecciona la versión de plantilla.")
    if (
        brief.creative_prompt is not None
        or brief.narrative_description is not None
        or brief.script is not None
        or brief.constraints
    ):
        raise RegistryError(
            "La plantilla requiere valores literales y narración por escena. Selecciona Asistido para interpretar un prompt, descripción o guion sin segmentar."
        )
    if brief.visual_style not in {None, "apve-dark"}:
        raise RegistryError(
            f"El estilo {brief.visual_style} es incompatible con el perfil fijo de esta plantilla."
        )
    if not brief.topic.strip() or not brief.objective.strip():
        raise RegistryError("El tema y el objetivo deben contener texto.")
    parameter_schema = definition.profile.parameter_schema
    schemas = _object(parameter_schema.get("properties"))
    supplied = brief.template_parameters or {}
    for name, value in supplied.items():
        if name not in schemas:
            raise RegistryError(f"Parámetro no admitido: {name}.")
        field = _object(schemas[name])
        _validate(str(field["title"]), value, field)
    for name in cast(list[str], parameter_schema["required"]):
        if name not in supplied:
            raise RegistryError(
                f"Falta el parámetro obligatorio «{_object(schemas[name])['title']}»."
            )
    has_dataset = "dataset" in definition.profile.accepted_inputs
    tables = brief.datasets or []
    if len(tables) != int(has_dataset):
        raise RegistryError(
            "Selecciona exactamente un dataset para los gráficos."
            if has_dataset
            else "Esta plantilla no admite datasets."
        )
    dataset = tables[0] if tables else None
    if dataset and len({column.key for column in dataset.columns}) != len(dataset.columns):
        raise RegistryError("El dataset contiene claves de columna duplicadas.")
    catalog = _layers(manifests)
    duration = sum(scene.target_duration_seconds for scene in definition.structure)
    ratio = brief.target_duration_seconds / duration
    scenes: list[dict[str, object]] = []

    for index, source in enumerate(definition.structure, 1):
        prefix = f"s{index}"
        seconds = source.target_duration_seconds * ratio
        max_frames = round(seconds * 30) - 1
        if max_frames < 0:
            raise RegistryError(f"La duración objetivo deja la escena {source.id} sin fotogramas.")
        selections: list[dict[str, object]] = []
        uses_data = False
        for position, layer in enumerate(_selections(source), 1):
            base = f"{prefix}.l{position}"
            reference = cast(
                str, supplied.get(f"{base}.resource", f"{layer.component_id}@{layer.version}")
            )
            resource = catalog[reference]
            props: JsonObject = {}
            prop_schema = _object(resource.props_schema.get("properties"))
            for name in prop_schema:
                key = f"{base}.{name}"
                if key in supplied:
                    props[name] = supplied[key]
                elif key in schemas:
                    field = _object(schemas[key])
                    if "default" in field:
                        props[name] = field["default"]
                    elif name in {"text", "title"} and field.get("type") == "string":
                        props[name] = brief.topic
            if dataset is not None and "dataset" in layer.props:
                props.update(_chart(dataset, supplied, resource.id))
                uses_data = True
            _validate(f"Escena {index} · {layer.id or resource.id}", props, resource.props_schema)
            offsets = [
                round((action.offset_us or 0) * 30 / 1_000_000) for action in layer.actions or []
            ]
            if any(not 0 <= frame <= max_frames for frame in offsets):
                raise RegistryError(
                    f"La duración de {source.id} deja una animación fuera de la escena."
                )
            if len(set(offsets)) != len(offsets):
                raise RegistryError(
                    f"{source.id} contiene animaciones que coinciden en un fotograma de la misma capa."
                )
            selections.append(
                layer.wire()
                | {"componentId": resource.id, "version": resource.version, "props": props}
            )
        wire = {name: value for name, value in source.wire().items() if value is not None}
        wire |= {
            "targetDurationSeconds": seconds,
            "template": brief.template.wire(),
            "layers": selections[1:] if source.environment else selections,
        }
        if source.environment:
            wire["environment"] = selections[0]
        if source.transition and source.transition.duration_in_frames > max_frames:
            wire["transition"] = source.transition.wire() | {"durationInFrames": max_frames}
        if source.camera and f"{prefix}.camera" in supplied:
            wire["camera"] = source.camera.wire() | {"preset": supplied[f"{prefix}.camera"]}
        if f"{prefix}.narration" in supplied:
            wire["narration"] = supplied[f"{prefix}.narration"]
        if dataset and uses_data:
            wire["datasetIds"] = [dataset.id]
        scenes.append(wire)

    if brief.audio_mode == "generated" and not any("narration" in scene for scene in scenes):
        raise RegistryError("La voz local requiere al menos un segmento literal de narración.")
    return CreativePlan.model_validate(
        {
            "schemaVersion": "1.0.0",
            "title": brief.topic,
            "narrative": brief.objective,
            "scenes": scenes,
            **({"datasets": [dataset.wire()]} if dataset else {}),
        }
    )
