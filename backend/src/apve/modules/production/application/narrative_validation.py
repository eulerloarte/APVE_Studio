"""Normalize a production's editorial intent and verify evidence before preparing speech."""

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import Decimal
from difflib import SequenceMatcher
from math import gcd
from uuid import NAMESPACE_URL, uuid5

from apve.shared_kernel.contracts import (
    AuthorizedEvidence,
    ClaimInput,
    CreativeNarrative,
    CreativePlan,
    CreativeScene,
    Dataset,
    Diagnostic,
    EvidenceCell,
    NarrativePlan,
    NarrativeProfile,
    NarrativeSegment,
    NormalizedProductionBrief,
    ProductionBrief,
)

_SENTENCES = re.compile(r"(?<=[.!?…])\s+|\n+")
_NUMBER = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?(?!\w)")


def normalize_production_brief(
    brief: ProductionBrief, *, verify_generated: bool = False
) -> NormalizedProductionBrief:
    profile = brief.narrative_profile or NarrativeProfile()
    format_ = profile.format
    width, height, fps = (
        (format_.width, format_.height, format_.fps) if format_ else (1080, 1920, 30)
    )
    divisor = gcd(width, height)
    aspect = f"{width // divisor}:{height // divisor}"
    if format_ and format_.aspect_ratio:
        x, y = map(int, format_.aspect_ratio.split(":"))
        if x * height != y * width:
            raise ValueError("La relación de aspecto contradice la resolución solicitada.")
    zones = profile.safe_zones
    if zones and (zones.top + zones.bottom >= 1 or zones.left + zones.right >= 1):
        raise ValueError("Las zonas seguras no dejan espacio para la composición.")
    duration = profile.duration
    tolerance = (
        duration.tolerance_seconds if duration and duration.tolerance_seconds is not None else 1
    )
    captions = profile.captions
    audio_mode = brief.audio_mode or ("imported" if brief.imported_audio else "none")
    return NormalizedProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "brief": brief.wire(),
            "requiredConstraints": {
                "durationStrict": duration.strict
                if duration and duration.strict is not None
                else True,
                "toleranceUs": round(tolerance * 1_000_000),
                "audioMode": audio_mode,
                "constraints": brief.constraints or [],
                **({"safeZones": zones.wire()} if zones else {}),
            },
            "preferences": {
                "format": {"width": width, "height": height, "fps": fps, "aspectRatio": aspect},
                "speed": profile.speed if profile.speed is not None else 1,
                "captions": {"enabled": True, "maxCharacters": 42}
                | (captions.wire() if captions else {}),
                "factualPolicy": profile.factual_policy
                or (
                    "VERIFY_GENERATED"
                    if verify_generated or brief.narrative_profile is not None
                    else "REPORT"
                ),
                "mix": profile.mix or "off",
            },
            "derived": {
                "targetUs": round(brief.target_duration_seconds * 1_000_000),
                "aspectRatio": aspect,
                "unavailable": [
                    "named-emphasis",
                    "ssml",
                    "timed-effects",
                    "custom-mix",
                    "caption-render-placement",
                ],
            },
        }
    )


def _cell(dataset: Dataset, binding: EvidenceCell) -> tuple[object, str | None, str]:
    column = next((item for item in dataset.columns if item.key == binding.column), None)
    if column is None or binding.row >= len(dataset.rows):
        raise ValueError("La evidencia apunta a una columna o fila inexistente.")
    row = dataset.rows[binding.row]
    if binding.column not in row or row[binding.column] is None:
        raise ValueError("La evidencia apunta a una celda vacía.")
    return row[binding.column], column.unit, column.kind


def _numeric(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("La evidencia requiere datos numéricos.")
    return Decimal(str(value))


def _matches_evidence(evidence: AuthorizedEvidence, datasets: dict[str, Dataset]) -> bool | None:
    if evidence.source == "EXTERNAL":
        # Frozen authorized excerpts support exact statements. APVE does not fetch provider URLs.
        if not evidence.external_reference or not evidence.excerpt:
            raise ValueError("La evidencia externa requiere referencia y extracto autorizado.")
        exact = (
            any(
                piece.strip() == evidence.statement.strip()
                for piece in _SENTENCES.split(evidence.excerpt)
            )
            or evidence.excerpt.strip() == evidence.statement.strip()
        )
        return True if exact else None
    if evidence.dataset_id not in datasets or evidence.cell is None or evidence.expected is None:
        raise ValueError("La evidencia requiere dataset autorizado, celda y valor esperado.")
    dataset = datasets[evidence.dataset_id]
    if evidence.period_cell or evidence.expected_period:
        if evidence.period_cell is None or not evidence.expected_period:
            raise ValueError("La evidencia de período requiere celda y período esperado.")
        if evidence.expected_period not in evidence.statement:
            raise ValueError("El período esperado no figura en la afirmación autorizada.")
        period, _, _ = _cell(dataset, evidence.period_cell)
        if period != evidence.expected_period:
            return False
    measured, unit, kind = _cell(dataset, evidence.cell)
    operation = evidence.operation or "cell"
    if operation != "cell":
        if evidence.other_cell is None or kind != "number":
            raise ValueError("El cálculo requiere dos celdas numéricas con la misma unidad.")
        baseline, base_unit, base_kind = _cell(dataset, evidence.other_cell)
        if base_unit != unit or base_kind != kind:
            raise ValueError("El cálculo requiere dos celdas numéricas con la misma unidad.")
        start, end = _numeric(baseline), _numeric(measured)
        if operation == "percent-change":
            if start == 0:
                raise ValueError("No se puede calcular una variación porcentual sobre cero.")
            measured, unit = (end - start) * 100 / abs(start), "%"
        else:
            measured = end - start
    expected = evidence.expected
    if kind == "number":
        expected_number = _numeric(expected)
        statement_values = {
            Decimal(piece.replace(",", ".")) for piece in _NUMBER.findall(evidence.statement)
        }
        if expected_number not in statement_values:
            raise ValueError("El valor esperado no figura en la afirmación autorizada.")
        if (
            evidence.unit
            and evidence.unit not in evidence.statement
            and not (evidence.unit == "%" and "por ciento" in evidence.statement.casefold())
        ):
            raise ValueError("La unidad esperada no figura en la afirmación autorizada.")
        return (
            unit == evidence.unit
            and (measured if isinstance(measured, Decimal) else _numeric(measured))
            == expected_number
        )
    if kind == "date":
        if not isinstance(expected, str) or not isinstance(measured, str):
            raise ValueError("La evidencia de fechas requiere valores ISO.")
        if expected not in evidence.statement:
            raise ValueError("La fecha esperada no figura en la afirmación autorizada.")
        return date.fromisoformat(measured) == date.fromisoformat(expected)
    if not isinstance(expected, str) or expected not in evidence.statement:
        raise ValueError("El valor esperado no figura en la afirmación autorizada.")
    return measured == expected


def _unique_by_id[T](items: Iterable[T], key: str) -> dict[str, T]:
    indexed: dict[str, T] = {}
    for item in items:
        value: str = getattr(item, key)
        if value in indexed:
            raise ValueError(f"Identificador narrativo duplicado: {value}")
        indexed[value] = item
    return indexed


def _utterance(text: str) -> str:
    return " ".join(text.split()).rstrip(".!?…").casefold()


def _diagnostic(code: str, text: str, *, block: bool = False) -> dict[str, object]:
    return Diagnostic.model_validate(
        {"code": code, "message": text, "severity": "error" if block else "warning"}
    ).wire()


def _retain_segments(plan: CreativePlan, prior: CreativePlan, revision: int) -> CreativePlan:
    current = plan.narrative_layout
    before = prior.narrative_layout
    if current is None or before is None:
        return plan
    previous: dict[str, list[NarrativeSegment]] = defaultdict(list)
    by_source: dict[str, list[NarrativeSegment]] = defaultdict(list)
    for part in before.segments:
        previous[part.source_id].append(part)
    for part in current.segments:
        by_source[part.source_id].append(part)
    identities: dict[str, str] = {}
    for source, parts in by_source.items():
        old = previous[source]
        comparison = SequenceMatcher(
            None, [part.text for part in old], [part.text for part in parts], autojunk=False
        )
        for block in comparison.get_matching_blocks():
            for number in range(block.size):
                identities[parts[block.b + number].id] = old[block.a + number].id
    reserved = {part.id for part in before.segments} | set(identities.values())
    for part in current.segments:
        if part.id not in identities and part.id in reserved:
            identities[part.id] = str(
                uuid5(NAMESPACE_URL, f"apve:segment:{revision}:{part.id}:{part.text}")
            )
    if all(old == new for old, new in identities.items()):
        return plan

    def remap(values: list[str]) -> list[str]:
        return [identities.get(value, value) for value in values]

    revised_scenes: list[dict[str, object]] = []
    for scene in plan.scenes:
        wire = scene.wire()
        if scene.narrative_trace:
            wire["narrativeTrace"] = scene.narrative_trace.wire() | {
                "segmentIds": remap(scene.narrative_trace.segment_ids),
            }
        if scene.intent and scene.intent.source_segment_ids is not None:
            wire["intent"] = scene.intent.wire() | {
                "sourceSegmentIds": remap(scene.intent.source_segment_ids)
            }
        revised_scenes.append(wire)
    return CreativePlan.model_validate(
        plan.wire()
        | {
            "scenes": revised_scenes,
            "narrativeLayout": current.wire()
            | {
                "segments": [
                    part.wire() | {"id": identities.get(part.id, part.id)}
                    for part in current.segments
                ],
                "storyBeats": [
                    beat.wire() | {"segmentIds": remap(beat.segment_ids)}
                    for beat in current.story_beats
                ],
                "sceneRequirements": [
                    requirement.wire() | {"segmentIds": remap(requirement.segment_ids or [])}
                    for requirement in current.scene_requirements
                ],
            },
        }
    )


def validate_narrative(
    production_id: str,
    normalized: NormalizedProductionBrief,
    plan: CreativePlan,
    *,
    revision: int = 1,
    proposal: CreativeNarrative | None = None,
    verified_on: date | None = None,
    reuse: NarrativePlan | None = None,
) -> NarrativePlan:
    brief = normalized.brief
    profile = brief.narrative_profile or NarrativeProfile()
    reuse_classification = bool(reuse and plan == reuse.plan)
    if reuse:
        plan = _retain_segments(plan, reuse.plan, revision)
    layout = plan.narrative_layout
    if layout is None:
        raise ValueError("Se requiere el NarrativeLayout global materializado.")
    scenes = _unique_by_id(plan.scenes, "id")
    segments = _unique_by_id(layout.segments, "id")
    beats = _unique_by_id(layout.story_beats, "id")
    evidence = _unique_by_id(profile.authorized_evidence or [], "id")
    datasets = {dataset.id: dataset for dataset in brief.datasets or []}
    source_types = {source.id: source.kind for source in layout.sources}
    generated = any(
        source.kind == "scene-narration" and source.provenance == "derived"
        for source in layout.sources
    )
    spoken = [scene.narration for scene in plan.scenes if scene.narration is not None]
    script = "\n".join(spoken)
    if brief.script is not None:
        script = "".join(spoken)
        if script != brief.script:
            raise ValueError("La narrativa modificó el guion literal.")

    diagnostics: list[dict[str, object]] = []
    claims: list[dict[str, object]] = []
    classifications: list[dict[str, object]] = []
    classified: dict[str, set[str]] = {}
    prior_claims = {claim.key: claim for claim in reuse.claims} if reuse else {}
    policy = normalized.preferences.factual_policy
    checked = verified_on or datetime.now(UTC).date()
    user_inputs = _unique_by_id(profile.claims or [], "key")
    inputs: list[ClaimInput] = (proposal.claims or []) if proposal else []
    if proposal is None and reuse and reuse_classification:
        for classification in reuse.classifications:
            if classification.key not in user_inputs:
                record = prior_claims.get(classification.key)
                inputs.append(
                    ClaimInput.model_validate(
                        {
                            "key": classification.key,
                            "statement": classification.statement,
                            "kind": classification.kind,
                            "entities": record.entities if record else [],
                            "evidenceIds": record.evidence_ids if record else [],
                        }
                    )
                )
    model_inputs = _unique_by_id(inputs, "key")
    # Match each declaration to the global plan's frozen scene text. Source instructions stay data.
    for entry in (*user_inputs.values(), *model_inputs.values()):
        model_input = entry.key in model_inputs and entry is model_inputs[entry.key]
        if model_input and entry.key in user_inputs:
            raise ValueError(
                "La propuesta reutilizó una clave de afirmación aportada por el usuario."
            )
        candidates = [scenes[id_] for id_ in entry.scene_ids or [] if id_ in scenes]
        if entry.scene_ids and len(candidates) != len(entry.scene_ids):
            raise ValueError("Una clasificación cita una escena desconocida.")
        refs: list[str] = []
        beat_ids: list[str] = []
        for scene in candidates if entry.scene_ids else scenes.values():
            trace = scene.narrative_trace
            if trace is None:
                raise ValueError("La escena carece de trazabilidad narrativa.")
            if entry.kind == "VISUAL_METAPHOR":
                if scene.intent and entry.statement in (scene.intent.metaphors or []):
                    refs.extend(trace.segment_ids)
                    beat_ids.extend(trace.story_beat_ids)
                continue
            matched_parts = _statement_parts(entry, scene, trace.segment_ids, segments)
            if matched_parts:
                refs.extend(matched_parts)
                beat_ids.extend(
                    id_
                    for id_ in trace.story_beat_ids
                    if set(beats[id_].segment_ids).intersection(matched_parts)
                )
                classified.setdefault(scene.id, set()).add(_utterance(entry.statement))
        if not refs and not (entry.kind == "VISUAL_METAPHOR" and beat_ids):
            raise ValueError(f"La afirmación {entry.key} carece de un anclaje en la narrativa.")
        framing: dict[str, object] = {
            "key": entry.key,
            "statement": entry.statement,
            "segmentIds": list(dict.fromkeys(refs)),
            "beatIds": list(dict.fromkeys(beat_ids)),
        }
        classifications.append(framing | {"kind": entry.kind})
        if entry.kind != "FACT":
            continue
        authorized = [
            evidence[id_]
            for id_ in entry.evidence_ids or []
            if id_ in evidence and evidence[id_].statement == entry.statement
        ]
        results: list[tuple[AuthorizedEvidence, bool]] = []
        for item in authorized:
            try:
                matched = _matches_evidence(item, datasets)
                if matched is not None:
                    results.append((item, matched))
            except ValueError:
                diagnostics.append(
                    _diagnostic("narrative.evidence.invalid", f"Evidencia incompleta: {item.id}.")
                )
        literal = any(source_types[segments[ref].source_id] == "script" for ref in refs)
        provenance = (
            "USER_PROVIDED"
            if literal
            else "LLM"
            if model_input
            else entry.provenance
            if any(item.source == entry.provenance for item in authorized)
            else "USER_PROVIDED"
        )
        claim_status = "UNVERIFIED"
        if results:
            claim_status = "VERIFIED" if all(result for _, result in results) else "CONTRADICTED"
        block = claim_status == "CONTRADICTED" or (
            claim_status == "UNVERIFIED"
            and (
                policy == "VERIFY_ALL"
                or (policy == "VERIFY_GENERATED" and generated and not literal)
            )
        )
        if claim_status != "VERIFIED":
            diagnostics.append(
                _diagnostic(
                    f"narrative.claim.{claim_status.lower()}",
                    f"{entry.key}: {entry.statement}",
                    block=block,
                )
            )
        previous = prior_claims.get(entry.key)
        claims.append(
            framing
            | {
                "id": str(uuid5(NAMESPACE_URL, f"apve:{production_id}:claim:{entry.key}")),
                "entities": entry.entities or [],
                "provenance": provenance,
                "status": claim_status,
                "evidenceIds": [item.id for item, _ in results],
                **(
                    {
                        "verifiedOn": previous.verified_on
                        if previous is not None
                        and previous.statement == entry.statement
                        and previous.status == claim_status
                        and previous.evidence_ids == [item.id for item, _ in results]
                        and previous.verified_on
                        else checked.isoformat()
                    }
                    if results
                    else {}
                ),
            }
        )
    for scene in plan.scenes:
        for utterance in _SENTENCES.split(scene.narration or ""):
            key = _utterance(utterance)
            if not key or key in classified.get(scene.id, set()):
                continue
            if policy == "VERIFY_ALL" or (policy == "VERIFY_GENERATED" and generated):
                diagnostics.append(
                    _diagnostic(
                        "narrative.classification.missing",
                        f"Contenido sin clasificación en {scene.id}.",
                        block=True,
                    )
                )
                break
            if _NUMBER.search(utterance):
                diagnostics.append(
                    _diagnostic(
                        "narrative.classification.quantity",
                        f"Cifra sin clasificación en {scene.id}.",
                    )
                )
                break
    relations = (
        (proposal.relations or [])
        if proposal
        else (reuse.relations if reuse and reuse_classification else [])
    )
    if any(
        relation.from_scene_id not in scenes
        or relation.to_scene_id not in scenes
        or relation.from_scene_id == relation.to_scene_id
        for relation in relations
    ):
        raise ValueError("Una relación narrativa contiene escenas inválidas.")
    return NarrativePlan.model_validate(
        {
            "schemaVersion": "1.0.0",
            "revision": revision,
            "plan": plan.wire(),
            "editorialScript": script,
            "claims": claims,
            "classifications": classifications,
            "relations": [item.wire() for item in relations],
            "status": "BLOCKED_REVIEW"
            if any(note["severity"] == "error" for note in diagnostics)
            else "READY",
            "diagnostics": diagnostics,
        }
    )


def _statement_parts(
    entry: ClaimInput,
    scene: CreativeScene,
    segment_ids: list[str],
    segments: dict[str, NarrativeSegment],
) -> list[str]:
    text = scene.narration or ""
    start = text.find(entry.statement)
    if start < 0:
        return []
    end = start + len(entry.statement)
    current = 0
    matches: list[str] = []
    for id_ in segment_ids:
        part = segments[id_]
        length = len(part.text)
        if current < end and current + length > start:
            matches.append(id_)
        current += length
    return matches
