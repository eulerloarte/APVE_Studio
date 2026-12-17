"""Deterministic materialization and validation of the narrative carried by a plan."""

import re
from collections.abc import Sequence
from hashlib import sha256
from math import ceil, isfinite

from .contracts import (
    CreativePlan,
    CreativeScene,
    Dataset,
    NarrativeIntent,
    NarrativeSegment,
    NarrativeSource,
    ProductionBrief,
)

_BREAK = re.compile(r"""[.!?…]["'»”’)]*\s+|\n[ \t\r]*\n+""")
_WORD = re.compile(r"\S*\w\S*")


def _segment(source: NarrativeSource, start: int, end: int) -> NarrativeSegment:
    assert source.text is not None
    return NarrativeSegment(
        id=f"{source.id}-{start}-{end}",
        sourceId=source.id,
        start=start,
        end=end,
        text=source.text[start:end],
    )


def _partition(
    source: NarrativeSource, start: int = 0, end: int | None = None
) -> list[NarrativeSegment]:
    assert source.text is not None
    end = len(source.text) if end is None else end
    cuts: list[int] = []
    for item in _BREAK.finditer(source.text, start, end):
        if _WORD.search(source.text, cuts[-1] if cuts else start, item.end()) and _WORD.search(
            source.text, item.end(), end
        ):
            cuts.append(item.end())
    # Keep large, punctuation-heavy inputs bounded without dropping any of their text.
    points = [start, *cuts[:: max(1, ceil(len(cuts) / 400))], end]
    return [_segment(source, left, right) for left, right in zip(points, points[1:], strict=False)]


def _source(identifier: str, kind: str, text: str, *, derived: bool = False) -> NarrativeSource:
    return NarrativeSource.model_validate(
        {
            "id": identifier,
            "kind": kind,
            "text": text,
            "provenance": "derived" if derived else "provided",
        }
    )


def creative_narrative_inputs(brief: ProductionBrief) -> list[NarrativeSegment]:
    """Provide stable references for the existing creative turn."""
    sources = [
        _source(kind, kind, text)
        for kind, text in (
            ("script", brief.script),
            ("description", brief.narrative_description),
            ("prompt", brief.creative_prompt),
            ("objective", brief.objective),
        )
        if text and text.strip()
    ]
    return [
        segment
        for source in sources
        for segment in (
            _partition(source)
            if source.kind == "script"
            else [_segment(source, 0, len(source.text or ""))]
        )
    ]


def _silent(scene: CreativeScene) -> bool:
    return bool(scene.intent and scene.intent.silent)


def _explicit_text(
    source: NarrativeSource, scenes: Sequence[CreativeScene]
) -> list[list[NarrativeSegment]]:
    assert source.text is not None
    words = list(re.finditer(r"\S+", source.text))
    cursor = 0
    result: list[list[NarrativeSegment]] = []
    for scene in scenes:
        spoken = (scene.narration or "").split()
        if spoken:
            stop = cursor + len(spoken)
            if _silent(scene) or [word.group() for word in words[cursor:stop]] != spoken:
                raise ValueError(
                    f"La narración de {scene.id} debe coincidir con el guion global, en orden."
                )
            left = words[cursor].start() if cursor else 0
            right = words[stop].start() if stop < len(words) else len(source.text)
            result.append(_partition(source, left, right))
            cursor = stop
        else:
            result.append([])
    if cursor != len(words):
        raise ValueError("La narración de las escenas deja texto sin asignar del guion global.")
    return result


def _allocate(
    source: NarrativeSource,
    scenes: Sequence[CreativeScene],
    *,
    assisted: bool,
) -> list[list[NarrativeSegment]]:
    assert source.text is not None
    chunks = _partition(source)
    known = {chunk.id: chunk for chunk in chunks}
    proposed = [
        [
            known[identifier]
            for identifier in (scene.intent.source_segment_ids or [])
            if identifier in known
        ]
        if assisted and scene.intent
        else []
        for scene in scenes
    ]
    if any(proposed):
        if [segment for group in proposed for segment in group] != chunks or any(
            _silent(scene) and group for scene, group in zip(scenes, proposed, strict=True)
        ):
            raise ValueError(
                "Las referencias de guion deben cubrir cada segmento una vez, en orden y en escenas narradas."
            )
        return proposed
    if not assisted and any(scene.narration and scene.narration.strip() for scene in scenes):
        return _explicit_text(source, scenes)
    active = [
        (index, scene.target_duration_seconds)
        for index, scene in enumerate(scenes)
        if not _silent(scene)
    ]
    if not active:
        raise ValueError("Asigna el guion global a una escena narrada.")
    result: list[list[NarrativeSegment]] = [[] for _ in scenes]
    spans = chunks
    if len(chunks) < len(active):
        # Word boundaries are a fallback for a run-on script or too few sentences.
        words = list(_WORD.finditer(source.text))
        if len(words) >= len(active):
            # Partition only into as many fragments as the plan needs.
            total = sum(length for _, length in active)
            elapsed = 0.0
            cuts = [0]
            for index, (_, length) in enumerate(active[:-1], 1):
                elapsed += length
                offset = max(
                    cuts[-1] + 1,
                    min(len(words) - len(active) + index, round(len(words) * elapsed / total)),
                )
                cuts.append(offset)
            edges = [0, *(words[index].start() for index in cuts[1:]), len(source.text)]
            spans = [
                _segment(source, start, end) for start, end in zip(edges, edges[1:], strict=False)
            ]
    active = active[: len(spans)]
    total = sum(length for _, length in active)
    elapsed = 0.0
    cursor = 0
    for index, (slot, length) in enumerate(active, 1):
        elapsed += length
        stop = min(
            len(spans) - len(active) + index, max(cursor + 1, round(len(spans) * elapsed / total))
        )
        result[slot] = spans[cursor:stop]
        cursor = stop
    return result


def _dataset_facts(dataset: Dataset) -> dict[str, object]:
    if len({column.key for column in dataset.columns}) != len(dataset.columns):
        raise ValueError(f"El dataset {dataset.id} tiene claves de columna duplicadas.")
    numbers = [column.key for column in dataset.columns if column.kind == "number"]
    comparisons: list[dict[str, object]] = []
    if len(dataset.rows) > 1:
        for key in numbers:
            first, last = dataset.rows[0].get(key), dataset.rows[-1].get(key)
            if (
                isinstance(first, (int, float))
                and not isinstance(first, bool)
                and isinstance(last, (int, float))
                and not isinstance(last, bool)
                and isfinite(first)
                and isfinite(last)
            ):
                comparisons.append(
                    {
                        "valueKey": key,
                        "firstRow": 0,
                        "lastRow": len(dataset.rows) - 1,
                        "direction": "increase"
                        if last > first
                        else "decrease"
                        if last < first
                        else "unchanged",
                    }
                )
    return {
        "datasetId": dataset.id,
        "variableKeys": numbers,
        "periodKeys": [column.key for column in dataset.columns if column.kind == "date"],
        "comparisons": comparisons,
    }


def _datasets(brief: ProductionBrief, plan: CreativePlan, *, assisted: bool) -> dict[str, Dataset]:
    found: dict[str, Dataset] = {}
    for dataset in [*([] if assisted else plan.datasets or []), *(brief.datasets or [])]:
        if dataset.id in found and found[dataset.id] != dataset:
            raise ValueError(
                f"El plan y el brief contienen versiones distintas del dataset {dataset.id}."
            )
        found[dataset.id] = dataset
    return found


def materialize_narrative(
    brief: ProductionBrief, plan: CreativePlan, *, assisted: bool = False
) -> CreativePlan:
    if len({scene.id for scene in plan.scenes}) != len(plan.scenes):
        raise ValueError("El plan contiene identificadores de escena duplicados.")
    if brief.script is not None and not brief.script.strip():
        raise ValueError("El guion global está vacío.")
    datasets = _datasets(brief, plan, assisted=assisted)
    facts = [_dataset_facts(table) for table in datasets.values()]
    context = [
        _source(kind, kind, text)
        for kind, text in (
            ("objective", brief.objective),
            ("prompt", brief.creative_prompt),
            ("description", brief.narrative_description),
        )
        if text and text.strip()
    ]
    sources = list(context)
    segments = [_segment(item, 0, len(item.text or "")) for item in context]
    allowed_source_ids = {item.id for item in creative_narrative_inputs(brief)}
    distribution: list[list[NarrativeSegment]]
    if brief.script is not None:
        source = _source("script", "script", brief.script)
        sources.append(source)
        distribution = _allocate(source, plan.scenes, assisted=assisted)
    else:
        distribution = [[] for _ in plan.scenes]
        for number, scene in enumerate(plan.scenes):
            if scene.narration and scene.narration.strip():
                if _silent(scene):
                    raise ValueError(
                        f"La escena {scene.id} se declara silenciosa y contiene narración."
                    )
                source = _source(
                    f"scene-{sha256(scene.id.encode()).hexdigest()}",
                    "scene-narration",
                    scene.narration,
                    derived=assisted,
                )
                sources.append(source)
                distribution[number].append(_segment(source, 0, len(scene.narration)))
    if (
        brief.script is not None
        and "".join(part.text for group in distribution for part in group) != brief.script
    ):
        raise ValueError("Los segmentos no reconstruyen literalmente el guion global.")
    unassigned_audio = brief.audio_mode == "imported" and not any(distribution)
    if unassigned_audio and any(_silent(scene) for scene in plan.scenes):
        raise ValueError(
            "Asigna un guion o segmentos al audio importado antes de declarar escenas silenciosas."
        )
    if brief.audio_mode in {"generated", "imported"}:
        narration_length = sum(len(part.text) for group in distribution for part in group)
        if brief.script is None:
            narration_length += max(0, sum(bool(group) for group in distribution) - 1)
        if narration_length > 16384:
            raise ValueError(
                "La narración supera los 16384 caracteres admitidos por el motor de audio."
            )
        for scene, group in zip(plan.scenes, distribution, strict=True):
            if group and not 1 <= len(_WORD.findall("".join(part.text for part in group))) <= 500:
                raise ValueError(f"La narración de {scene.id} requiere entre 1 y 500 palabras.")

    for table in datasets.values():
        sources.append(
            NarrativeSource(
                id=f"dataset-ref-{len(sources)}",
                kind="dataset",
                datasetId=table.id,
                provenance="provided",
            )
        )
    context_ids = [segment.id for segment in segments]
    beats: list[dict[str, object]] = []
    requirements: list[dict[str, object]] = []
    scenes: list[dict[str, object]] = []
    for number, (scene, spoken) in enumerate(zip(plan.scenes, distribution, strict=True), 1):
        intent = scene.intent or NarrativeIntent()
        proposed = intent.source_segment_ids or []
        if assisted and set(proposed) - allowed_source_ids:
            raise ValueError(f"La escena {scene.id} tiene referencias narrativas desconocidas.")
        if set(scene.dataset_ids or []) - datasets.keys():
            raise ValueError(f"La escena {scene.id} tiene datasets desconocidos.")
        for layer in [*scene.layers, *([scene.environment] if scene.environment else [])]:
            binding = layer.props.get("dataset")
            if isinstance(binding, dict) and binding.get("id") not in (scene.dataset_ids or []):
                raise ValueError(
                    f"El binding de datos de {scene.id} no identifica un dataset de la escena."
                )
        data_ids = scene.dataset_ids or []
        references = [item.id for item in spoken]
        segments.extend(spoken)
        referenced_context = [
            identifier for identifier in context_ids if identifier in proposed
        ] or context_ids
        limits = list(dict.fromkeys([*(brief.constraints or []), *(intent.constraints or [])]))
        beat_ids: list[str] = []
        for part_index, segment in enumerate(spoken or [None], 1):
            beat_id = f"beat-{number}-{part_index}"
            beat_ids.append(beat_id)
            beats.append(
                {
                    "id": beat_id,
                    "narrativePurpose": scene.narrative_purpose,
                    **({"purpose": intent.purpose} if intent.purpose else {}),
                    "segmentIds": [*([segment.id] if segment else []), *referenced_context],
                    "entities": intent.entities or [],
                    "concepts": intent.concepts or [brief.topic],
                    "datasetIds": data_ids,
                    "constraints": limits,
                    "estimatedDurationSeconds": max(
                        0.001, scene.target_duration_seconds / max(1, len(spoken))
                    ),
                }
            )
        requirement_id = f"requirement-{number}"
        intent_wire = intent.wire()
        intent_wire.pop("sourceSegmentIds", None)
        intent_wire.pop("silent", None)
        requirements.append(
            {
                "schemaVersion": "1.0.0",
                "id": requirement_id,
                "narrativePurpose": scene.narrative_purpose,
                "concepts": intent.concepts or [brief.topic],
                "targetDurationSeconds": scene.target_duration_seconds,
                "datasetIds": data_ids,
                "storyBeatIds": beat_ids,
                "segmentIds": [*references, *referenced_context],
                "constraints": limits,
                "anchorIds": [anchor.id for anchor in scene.anchors or []],
                **(
                    {"theme": brief.visual_style}
                    if brief.visual_style
                    and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", brief.visual_style)
                    else {}
                ),
                **({"intent": intent_wire} if intent_wire else {}),
            }
        )
        wire = scene.wire()
        if scene.intent and scene.intent.source_segment_ids is not None:
            wire["intent"] = scene.intent.wire() | {
                "sourceSegmentIds": [*references, *referenced_context]
            }
        if spoken:
            wire["narration"] = "".join(part.text for part in spoken)
        else:
            wire.pop("narration", None)
        wire["narrativeTrace"] = {
            "delivery": "spoken" if spoken else "unassigned" if unassigned_audio else "silent",
            "segmentIds": references,
            "storyBeatIds": beat_ids,
            "requirementIds": [requirement_id],
            "shots": [
                {
                    "id": f"shot-{number}",
                    **({"camera": scene.camera.wire()} if scene.camera else {}),
                }
            ],
        }
        scenes.append(wire)
    return CreativePlan.model_validate(
        plan.wire()
        | {
            "datasets": [item.wire() for item in datasets.values()],
            "scenes": scenes,
            "narrativeLayout": {
                "schemaVersion": "1.0.0",
                "normalization": "whitespace-only",
                "sources": [item.wire() for item in sources],
                "segments": [item.wire() for item in segments],
                "storyBeats": beats,
                "sceneRequirements": requirements,
                "dataFacts": facts,
            },
        }
    )
