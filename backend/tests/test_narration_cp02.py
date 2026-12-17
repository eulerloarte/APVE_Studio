import math
import wave
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.adapters import PiperTTS
from apve.modules.audio.application import AudioPipeline
from apve.modules.audio.domain import AudioError
from apve.modules.audio.ports import MeasuredWord, SpeechSegment
from apve.modules.audio.public import measure_narration, prepare_narration
from apve.modules.production.application.dto import NewProductionBrief
from apve.modules.production.public import (
    definitive_script,
    normalize_production_brief,
    resolve_narrative,
    validate_narrative,
)
from apve.shared_kernel.contracts import (
    CreativeNarrative,
    ModelReference,
    NarrativePlan,
    NormalizedProductionBrief,
    ProductionBrief,
    VoiceProfile,
)
from apve.shared_kernel.typologies import matching_stored_typologies, normalize_typologies

_LITERAL = "  La API publica datos. \r\nDatos revisados. "
_DATASET = {
    "schemaVersion": "1.0.0",
    "id": "metrics",
    "title": "Alertas",
    "columns": [
        {"key": "rate", "label": "Tasa", "kind": "number", "unit": "%"},
        {"key": "date", "label": "Día", "kind": "date"},
    ],
    "rows": [{"rate": 15, "date": "2026-06-01"}, {"rate": 30, "date": "2026-06-02"}],
}


def _brief(**changes: object) -> ProductionBrief:
    return ProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "topic": "Alertas",
            "objective": "Explicar las mediciones",
            "audience": "Operadores",
            "language": "es-PE",
            "targetDurationSeconds": 4,
            "mode": "ASSISTED",
            "audioMode": "generated",
            "voiceProfileId": "es_MX-ald-medium",
            "script": _LITERAL,
            **changes,
        }
    )


def _literal(brief: ProductionBrief) -> tuple[NormalizedProductionBrief, NarrativePlan]:
    normalized = normalize_production_brief(brief)
    plan = definitive_script(brief)
    assert plan is not None
    return normalized, validate_narrative("demo", normalized, plan, verified_on=date(2026, 12, 14))


def test_visual_niches_are_strict_on_creation_and_keep_historical_profiles_readable() -> None:
    profile = {"typologies": ["tecnico-consola", "analisis-y-guia"], "captions": {"enabled": False}}
    brief = _brief(narrativeProfile=profile)
    created = NewProductionBrief.model_validate(brief.wire())
    assert created.narrative_profile and created.narrative_profile.wire() == profile
    assert normalize_production_brief(created).preferences.captions.enabled is False

    old_profile = profile | {
        "typologies": ["programacion", "inteligencia-artificial", "hibrido", "finanzas"]
    }
    existing = _brief(narrativeProfile=old_profile)
    assert existing.narrative_profile and existing.narrative_profile.wire() == old_profile
    active = normalize_typologies(existing.narrative_profile.typologies or [])
    assert active == ["tecnico-consola", "analisis-y-guia"]
    lookup = matching_stored_typologies(active)
    assert {"programacion", "tecnico-consola", "finanzas", "analisis-y-guia"}.issubset(lookup)
    assert "hibrido" not in lookup
    with pytest.raises(ValidationError, match="tecnico-consola"):
        NewProductionBrief.model_validate(existing.wire())
    with pytest.raises(ValidationError, match="unexpected"):
        NewProductionBrief.model_validate(
            brief.wire() | {"narrativeProfile": profile | {"unexpected": True}}
        )


def test_normalization_and_global_literal_plan_preserve_order_whitespace_and_defaults() -> None:
    brief = _brief(
        narrativeProfile={
            "format": {"width": 1920, "height": 1080, "fps": 24, "aspectRatio": "16:9"},
            "duration": {"toleranceSeconds": 0},
            "typologies": ["programacion", "hibrido"],
            "platform": "web",
            "visualDescription": "Una serie horizontal",
            "safeZones": {"top": 0.1, "right": 0.2, "bottom": 0.1, "left": 0.2},
            "pronunciation": [{"term": "API", "spoken": "a pe i"}],
        }
    )
    normalized, narrative = _literal(brief)
    assert normalized.brief == brief
    assert normalized.required_constraints.tolerance_us == 0
    assert normalized.preferences.format.fps == 24
    assert normalized.derived.aspect_ratio == "16:9"
    assert narrative.editorial_script == _LITERAL
    layout = narrative.plan.narrative_layout
    assert layout is not None
    assert "".join(part.text for part in layout.segments if part.source_id == "script") == _LITERAL
    assert len(layout.story_beats) == len(layout.scene_requirements) == 2
    speech = prepare_narration("demo", normalized, narrative)
    assert speech.script.editorial == _LITERAL
    assert speech.budget.spoken_word_count == 8 and speech.scenes[0].pause_after_us == 120_000
    abbreviation = speech.script.words[1]
    assert abbreviation.original == "API"
    assert (
        speech.script.spoken[abbreviation.normalized_start : abbreviation.normalized_end]
        == "a pe i"
    )


def test_claim_provenance_numeric_calculation_contradiction_date_and_stable_identity() -> None:
    statements = [
        "La tasa fue 25%.",
        "La variación fue 100%.",
        "La fecha fue 2026-06-02.",
        "El informe es público.",
        "Quizá sea una señal.",
    ]
    entries = [
        {
            "key": f"c{idx}",
            "statement": line,
            "kind": "HYPOTHESIS" if idx == 5 else "FACT",
            "evidenceIds": [f"e{idx}"],
        }
        for idx, line in enumerate(statements, 1)
    ]
    evidence = [
        {
            "id": "e1",
            "statement": statements[0],
            "source": "DATASET",
            "datasetId": "metrics",
            "cell": {"row": 1, "column": "rate"},
            "unit": "%",
            "expected": 25,
        },
        {
            "id": "e2",
            "statement": statements[1],
            "source": "DATASET",
            "datasetId": "metrics",
            "cell": {"row": 1, "column": "rate"},
            "otherCell": {"row": 0, "column": "rate"},
            "operation": "percent-change",
            "unit": "%",
            "expected": 100,
        },
        {
            "id": "e3",
            "statement": statements[2],
            "source": "DATASET",
            "datasetId": "metrics",
            "cell": {"row": 1, "column": "date"},
            "expected": "2026-06-02",
        },
    ]
    brief = _brief(
        script=" ".join(statements),
        datasets=[_DATASET],
        narrativeProfile={
            "claims": entries,
            "authorizedEvidence": evidence,
            "factualPolicy": "REPORT",
        },
    )
    normalized, narrative = _literal(brief)
    assert narrative.status == "BLOCKED_REVIEW" and narrative.editorial_script == brief.script
    assert [claim.status for claim in narrative.claims] == [
        "CONTRADICTED",
        "VERIFIED",
        "VERIFIED",
        "UNVERIFIED",
    ]
    assert {claim.provenance for claim in narrative.claims} == {"USER_PROVIDED"}
    assert narrative.claims[-1].evidence_ids == [] and narrative.claims[-1].verified_on is None
    assert all(claim.segment_ids and claim.beat_ids for claim in narrative.claims)
    assert narrative.claims[0].verified_on == "2026-12-14"
    assert narrative.classifications[-1].kind == "HYPOTHESIS"
    with pytest.raises(AudioError, match="validación factual"):
        prepare_narration("demo", normalized, narrative)

    new_text = "La tasa fue 30%."
    revised = _brief(
        script=" ".join([new_text, *statements[1:]]),
        datasets=[_DATASET],
        narrativeProfile={
            "claims": [entries[0] | {"statement": new_text}, *entries[1:]],
            "authorizedEvidence": [
                evidence[0] | {"statement": new_text, "expected": 30},
                *evidence[1:],
            ],
        },
    )
    _, accepted = _literal(revised)
    assert accepted.status == "READY" and accepted.claims[0].status == "VERIFIED"
    assert accepted.claims[0].id == narrative.claims[0].id


def test_generated_claims_use_authorized_evidence_and_classification_before_voice() -> None:
    brief = _brief(narrativeProfile={}, datasets=[_DATASET])
    brief = ProductionBrief.model_validate(
        {key: value for key, value in brief.wire().items() if key != "script"}
    )
    proposal = CreativeNarrative.model_validate(
        {
            "schemaVersion": "1.0.0",
            "narrative": "Compara técnicas y cierra con el resultado",
            "units": [
                {
                    "id": "program",
                    "narrativePurpose": "Demostrar",
                    "narration": "La API publica datos.",
                    "estimatedDurationSeconds": 2,
                    "datasetIds": [],
                    "intent": {
                        "typology": "programacion",
                        "events": ["publicación"],
                        "representations": ["terminal"],
                    },
                },
                {
                    "id": "finance",
                    "narrativePurpose": "Comparar",
                    "narration": "La tasa fue 30%.",
                    "estimatedDurationSeconds": 2,
                    "datasetIds": ["metrics"],
                    "intent": {"typology": "finanzas", "purpose": "Comparison"},
                },
            ],
            "relations": [{"fromSceneId": "program", "toSceneId": "finance", "kind": "explains"}],
            "claims": [
                {
                    "key": "result",
                    "kind": "FACT",
                    "statement": "La tasa fue 30%.",
                    "sceneIds": ["finance"],
                    "evidenceIds": ["inventada"],
                },
            ],
        }
    )
    plan = resolve_narrative(brief, proposal)
    narrative = validate_narrative(
        "demo", normalize_production_brief(brief), plan, proposal=proposal
    )
    assert narrative.status == "BLOCKED_REVIEW" and len(narrative.relations) == 1
    assert narrative.claims[0].provenance == "LLM" and narrative.claims[0].evidence_ids == []
    assert {note.code for note in narrative.diagnostics} == {
        "narrative.claim.unverified",
        "narrative.classification.missing",
    }
    assert plan.scenes[0].intent and plan.scenes[0].intent.events == ["publicación"]
    assert plan.scenes[1].intent and plan.scenes[1].intent.typology == "finanzas"


class _Audio:
    sample_rate = 16_000
    reference = ModelReference.model_validate({"id": "cp02-fixture", "version": "1"})

    def __init__(self, speech: str, missing: str | None = None, *, seconds: float = 1.6) -> None:
        self.operations: list[str] = []
        self.windows: list[SpeechSegment] = []
        self.speech = speech
        self.missing = missing
        self.seconds = seconds

    def prepare(self, source: Path, output: Path) -> tuple[int, int]:
        self.operations.append("prepare")
        output.write_bytes(source.read_bytes())
        with wave.open(str(output), "rb") as pcm:
            duration = pcm.getnframes() * 1_000_000 // pcm.getframerate()
        return duration, duration

    def mix(self, voice: Path, tracks: list[Path], output: Path) -> None:
        raise AssertionError("No hay pistas configuradas.")

    def transcribe(self, audio: Path, language: str) -> list[SpeechSegment]:
        self.operations.append("asr")
        with wave.open(str(audio), "rb") as pcm:
            duration = pcm.getnframes() / pcm.getframerate()
        return [SpeechSegment(self.speech, 0, duration)]

    def align(
        self, audio: Path, language: str, segments: list[SpeechSegment]
    ) -> list[MeasuredWord]:
        self.operations.append("align")
        if not self.windows:
            self.windows.extend(segments)
        result: list[MeasuredWord] = []
        for segment in segments:
            for index, word in enumerate(segment.text.split()):
                if word.rstrip(".") != self.missing:
                    start = round(segment.start * 1_000_000) + index * 100_000
                    result.append(MeasuredWord(word, start, start + 50_000, 0.95))
        return result


class _TTS(PiperTTS):
    def __init__(self, folder: Path, instrument: _Audio) -> None:
        super().__init__(folder)
        self.instrument = instrument

    def synthesize(self, text: str, output: Path, profile: VoiceProfile) -> None:
        self.instrument.operations.append("synth")
        frames = round(self.instrument.sample_rate * self.instrument.seconds / profile.speed)
        with wave.open(str(output), "wb") as pcm:
            pcm.setparams((1, 2, self.instrument.sample_rate, frames, "NONE", "not compressed"))
            pcm.writeframes(b"\x01\x01" * frames)


def test_measured_clock_caption_switch_missing_words_and_strict_block(tmp_path: Path) -> None:
    normalized, narrative = _literal(
        _brief(targetDurationSeconds=6, narrativeProfile={"captions": {"enabled": False}})
    )
    speech = prepare_narration("demo", normalized, narrative)
    fixture = _Audio("La a pe i publica datos. Datos revisados.", "revisados")
    storage = LocalStorage(tmp_path)
    pipeline = AudioPipeline(storage, _TTS(tmp_path, fixture), fixture, fixture, fixture)
    measured = measure_narration("jobs/audio", normalized, narrative, speech, pipeline)
    assert fixture.operations[:4] == ["synth", "synth", "prepare", "align"]
    assert fixture.windows[1].start == 1.72
    assert measured.duration_us == 3_320_000 and measured.status == "BLOCKED_DURATION"
    assert measured.caption_plan is None and not storage.path("jobs/audio/captions.json").exists()
    assert measured.manifest and measured.manifest.captions is None
    assert measured.alignment and measured.acoustics
    assert measured.acoustics.clipped_samples == 0
    assert [word.word_id for word in measured.alignment.words] == [
        word.id for word in speech.script.words
    ]
    final = measured.alignment.words[-1]
    assert final.status == "unaligned" and final.start_us is None and final.end_us is None
    assert measured.alignment.words[-2].start_us == 1_720_000


def test_global_aligned_windows_and_stable_unchanged_words(tmp_path: Path) -> None:
    normalized, narrative = _literal(_brief())
    speech = prepare_narration("demo", normalized, narrative)
    fixture = _Audio("La a pe i publica datos. Datos revisados.")
    pipeline = AudioPipeline(
        LocalStorage(tmp_path), _TTS(tmp_path, fixture), fixture, fixture, fixture
    )
    measured = measure_narration("jobs/complete", normalized, narrative, speech, pipeline)
    assert measured.status == "READY" and measured.caption_plan and measured.alignment
    assert measured.alignment.words[-2].start_us == 1_720_000
    assert len(measured.caption_plan.cues) == 2
    new, draft = _literal(_brief(script=_LITERAL.replace("publica", "ya publica")))
    revision = validate_narrative("demo", new, draft.plan, revision=2, reuse=narrative)
    revised = prepare_narration("demo", new, revision, revision=2, previous=speech)
    stable = {word.original: word.id for word in speech.script.words}
    assert all(
        word.id == stable[word.original] for word in revised.script.words if word.original != "ya"
    )
    assert (
        next(word.id for word in revised.script.words if word.original == "ya")
        not in stable.values()
    )
    assert narrative.plan.narrative_layout and revision.plan.narrative_layout
    old = narrative.plan.narrative_layout.segments[-1]
    retained = revision.plan.narrative_layout.segments[-1]
    assert retained.id == old.id and retained.text == old.text and retained.start != old.start


def test_editable_speech_can_retry_speed_once_and_keep_the_same_editorial_text(
    tmp_path: Path,
) -> None:
    brief = _brief(
        narrativeProfile={
            "factualPolicy": "REPORT",
            "duration": {"toleranceSeconds": 0.05, "editableSpeedAdjustment": True},
        }
    )
    brief = ProductionBrief.model_validate(
        {key: value for key, value in brief.wire().items() if key != "script"}
    )
    proposal = CreativeNarrative.model_validate(
        {
            "schemaVersion": "1.0.0",
            "narrative": "Datos revisados",
            "units": [
                {
                    "id": "summary",
                    "narrativePurpose": "Presentación",
                    "narration": "Datos revisados.",
                    "estimatedDurationSeconds": 4,
                    "datasetIds": [],
                    "intent": {},
                }
            ],
        }
    )
    context = normalize_production_brief(brief)
    narrative = validate_narrative(
        "demo", context, resolve_narrative(brief, proposal), proposal=proposal
    )
    prep = prepare_narration("demo", context, narrative)
    fixture = _Audio("Datos revisados.", seconds=4.24)
    engine = AudioPipeline(
        LocalStorage(tmp_path), _TTS(tmp_path, fixture), fixture, fixture, fixture
    )
    result = measure_narration("jobs/adjustable", context, narrative, prep, engine)
    assert result.status == "READY" and result.duration_us == 4_000_000
    assert result.calibration and math.isclose(result.calibration.adjusted_speed, 1.06)
    assert result.manifest and result.manifest.original_script == "Datos revisados."
    assert fixture.operations.count("synth") == 2


def test_no_audio_uses_explicit_duration_without_words_or_captions() -> None:
    normalized, narrative = _literal(_brief(audioMode="none"))
    speech = prepare_narration("demo", normalized, narrative)
    measured = measure_narration("jobs/none", normalized, narrative, speech)
    assert measured.duration_us == 4_000_000
    assert measured.alignment is None and measured.caption_plan is None and not speech.script.words
