"""T02 and T03 artifacts over the existing synthesis and alignment pipeline."""

import array
import math
import sys
import wave
from collections import defaultdict
from collections.abc import Callable
from difflib import SequenceMatcher
from uuid import NAMESPACE_URL, uuid5

from apve.shared_kernel.contracts import (
    AcousticValidation,
    AudioManifest,
    NarrationPreparation,
    NarrationTimeline,
    NarrativePlan,
    NormalizedProductionBrief,
    SpeechWord,
)

from .application import AudioArtifacts, AudioPipeline, diagnostic
from .domain import AudioError, NormalizedScript, ScriptWord, normalize_spanish
from .scene_voice import SegmentScript

_PAUSE_US = 120_000
_REFERENCE_WPM = 150
_MAX_SPEED_ADJUSTMENT = 0.08


def prepare_narration(
    production_id: str,
    normalized: NormalizedProductionBrief,
    narrative: NarrativePlan,
    *,
    revision: int = 1,
    previous: NarrationPreparation | None = None,
) -> NarrationPreparation:
    if narrative.status != "READY":
        raise AudioError("La validación factual debe concluir antes de preparar la voz.")
    profile = normalized.brief.narrative_profile
    entries = (profile.pronunciation or []) if profile else []
    readings = {entry.term: entry.spoken for entry in entries}
    if len(readings) != len(entries) or any(
        not any(char.isalnum() for char in entry.spoken) for entry in entries
    ):
        raise AudioError(
            "El diccionario de pronunciación contiene términos duplicados o sin palabras."
        )
    language = normalized.brief.language.split("-")[0]
    selected = [(scene.id, scene.narration) for scene in narrative.plan.scenes if scene.narration]
    if normalized.required_constraints.audio_mode == "none":
        selected = []
    editorial = narrative.editorial_script if selected else ""
    spoken: list[str] = []
    words: list[dict[str, object]] = []
    segments: list[dict[str, object]] = []
    prior: dict[str, list[SpeechWord]] = defaultdict(list)
    if previous:
        for word in previous.script.words:
            prior[word.scene_id].append(word)
    cursor = 0
    spoken_offset = 0
    for index, (scene_id, text) in enumerate(selected):
        start = editorial.find(text, cursor)
        if start < 0 or editorial[cursor:start].strip():
            raise AudioError("La voz propuesta no reconstruye el guion editorial.")
        gap = editorial[cursor:start]
        spoken.append(gap)
        spoken_offset += len(gap)
        scene = normalize_spanish(text, pronunciation=readings if language == "es" else None)
        previous_words = prior[scene_id]
        comparison = SequenceMatcher(
            None,
            [(word.original, word.spoken) for word in previous_words],
            [(word.original, word.spoken) for word in scene.words],
            autojunk=False,
        )
        unchanged = {
            block.b + offset: previous_words[block.a + offset].id
            for block in comparison.get_matching_blocks()
            for offset in range(block.size)
        }
        for position, word in enumerate(scene.words):
            identifier = unchanged.get(position) or str(
                uuid5(
                    NAMESPACE_URL,
                    f"apve:{production_id}:speech:{scene_id}:{revision}:{position}:{word.original}:{word.spoken}",
                )
            )
            words.append(
                {
                    "id": identifier,
                    "sceneId": scene_id,
                    "original": word.original,
                    "spoken": word.spoken,
                    "originalStart": start + word.original_start,
                    "originalEnd": start + word.original_end,
                    "normalizedStart": spoken_offset + word.normalized_start,
                    "normalizedEnd": spoken_offset + word.normalized_end,
                }
            )
        cursor = start + len(text)
        spoken.append(scene.spoken)
        spoken_offset += len(scene.spoken)
        pause = (
            _PAUSE_US
            if index + 1 < len(selected)
            and normalized.required_constraints.audio_mode == "generated"
            else 0
        )
        segments.append({"id": scene_id, "start": start, "end": cursor, "pauseAfterUs": pause})
    if editorial[cursor:].strip():
        raise AudioError("La segmentación acústica dejó texto editorial sin asignar.")
    spoken_text = "".join(spoken) + editorial[cursor:]
    spoken_count = sum(len(segment.split()) for segment in spoken)
    wpm = _REFERENCE_WPM * normalized.preferences.speed
    pauses = (
        _PAUSE_US * max(0, len(segments) - 1)
        if normalized.required_constraints.audio_mode == "generated"
        else 0
    )
    return NarrationPreparation.model_validate(
        {
            "schemaVersion": "1.0.0",
            "revision": revision,
            "narrativeRevision": narrative.revision,
            "script": {
                "editorial": editorial,
                "spoken": spoken_text,
                "words": words,
                "pronunciation": [entry.wire() for entry in entries],
            },
            "budget": {
                "targetUs": normalized.derived.target_us,
                "toleranceUs": normalized.required_constraints.tolerance_us,
                "estimatedUs": round(spoken_count * 60_000_000 / wpm) + pauses,
                "spokenWordCount": spoken_count,
                "wordsPerMinute": wpm,
            },
            "scenes": segments,
        }
    )


def _spoken(
    prep: NarrationPreparation, language: str
) -> tuple[NormalizedScript | None, tuple[SegmentScript, ...]]:
    if not prep.script.words:
        return None, ()
    dictionary = {entry.term: entry.spoken for entry in prep.script.pronunciation}
    original = prep.script.editorial
    speech = NormalizedScript(
        original,
        prep.script.spoken,
        tuple(
            ScriptWord(
                word.original,
                word.spoken,
                word.original_start,
                word.original_end,
                word.normalized_start,
                word.normalized_end,
            )
            for word in prep.script.words
        ),
    )
    scenes: list[SegmentScript] = []
    for item in prep.scenes:
        text = original[item.start : item.end]
        spoken = normalize_spanish(
            text, pronunciation=dictionary if language.split("-")[0] == "es" else None
        )
        scenes.append(SegmentScript(item.id, text, spoken.spoken, item.pause_after_us))
    return speech, tuple(scenes)


def _measure(pipeline: AudioPipeline, artifacts: AudioArtifacts) -> AcousticValidation:
    voice = artifacts.manifest.voice
    if voice.byte_size is None:
        raise AudioError("La referencia a la voz procesada carece de tamaño.")
    path = pipeline.storage.verify(voice.uri, voice.sha256, voice.byte_size)
    peak = clipped = counted = 0
    with wave.open(str(path), "rb") as pcm:
        if pcm.getnchannels() != 1 or pcm.getsampwidth() != 2:
            raise AudioError("La pista procesada debe ser PCM mono de 16 bits.")
        frames = pcm.getnframes()
        duration_us = frames * 1_000_000 // pcm.getframerate()
        while raw := pcm.readframes(32768):
            samples = array.array("h")
            samples.frombytes(raw)
            if sys.byteorder != "little":
                samples.byteswap()
            counted += len(samples)
            peak = max(peak, max(abs(sample) for sample in samples))
            clipped += sum(sample <= -32768 or sample >= 32767 for sample in samples)
    if frames != counted or duration_us != artifacts.manifest.duration_us:
        raise AudioError("La pista procesada está truncada o su reloj PCM no coincide.")
    source_us = (
        artifacts.manifest.time_map[0].source_end_us if artifacts.manifest.time_map else duration_us
    )
    words = artifacts.alignment.words
    coverage = sum(word.status == "aligned" for word in words) / len(words) if words else 0
    return AcousticValidation.model_validate(
        {
            "coverage": coverage,
            "peakDbfs": round(20 * math.log10(peak / 32768), 3) if peak else -200,
            "clippedSamples": clipped,
            "frames": frames,
            "durationDeltaUs": abs(source_us - duration_us),
            "perceptualReview": "PENDING",
        }
    )


def _duration_exceeded(prep: NarrationPreparation, manifest: AudioManifest) -> bool:
    return abs(manifest.duration_us - prep.budget.target_us) > prep.budget.tolerance_us


def measure_narration(
    work: str,
    normalized: NormalizedProductionBrief,
    narrative: NarrativePlan,
    prep: NarrationPreparation,
    pipeline: AudioPipeline | None = None,
    *,
    on_artifacts: Callable[[AudioArtifacts], None] | None = None,
) -> NarrationTimeline:
    if narrative.status != "READY" or prep.narrative_revision != narrative.revision:
        raise AudioError("T03 requiere el guion y la validación factual de la misma revisión.")
    mode = normalized.required_constraints.audio_mode
    base = {"schemaVersion": "1.0.0", "speechRevision": prep.revision, "audioMode": mode}
    if mode == "none":
        return NarrationTimeline.model_validate(
            base
            | {
                "durationUs": normalized.derived.target_us,
                "status": "READY",
                "diagnostics": [],
            }
        )
    if pipeline is None:
        raise AudioError("La producción con voz requiere el pipeline local de Audio.")
    brief = normalized.brief
    if (
        prep.script.editorial != narrative.editorial_script
        or prep.budget.target_us != normalized.derived.target_us
    ):
        raise AudioError(
            "El guion acústico no corresponde al texto editorial o a la duración aprobada."
        )
    if brief.language.split("-")[0] != "es":
        raise AudioError("El alineador local instalado admite español.")
    speech, scenes = _spoken(prep, brief.language)
    profile = brief.narrative_profile
    source = brief.imported_audio
    tracks = (
        *((profile.music or []) if profile else []),
        *((profile.effects or []) if profile else []),
    )
    mixes = tracks if normalized.preferences.mix == "existing-voice-mix" else ()
    if len(mixes) > 4:
        raise AudioError("La mezcla existente admite hasta cuatro pistas autorizadas.")
    generated = mode == "generated"
    if generated and (speech is None or not scenes):
        raise AudioError("La síntesis requiere texto editorial.")
    if not generated and source is None:
        raise AudioError("La producción requiere una referencia de audio importado verificable.")

    def render(directory: str, speed: float) -> AudioArtifacts:
        audio = (
            pipeline.generate(
                directory, None, brief.voice_profile_id, scene_scripts=scenes, speed=speed
            )
            if generated
            else source
        )
        assert audio is not None
        return pipeline.align(
            directory,
            audio,
            brief.language,
            None if generated else prep.script.editorial or None,
            generated=generated,
            voice_id=brief.voice_profile_id,
            speed=speed,
            mixes=mixes,
            scene_scripts=scenes,
            original_script=prep.script.editorial or None,
            prepared_script=speech,
            word_metadata=prep.script.words,
            caption_preferences=normalized.preferences.captions,
            check_correspondence=True,
        )

    speed = float(normalized.preferences.speed)
    artifacts = render(work, speed)
    first = artifacts.manifest
    strict = normalized.required_constraints.duration_strict
    duration_policy = profile.duration if profile else None
    calibration: dict[str, object] = {}
    if (
        generated
        and strict
        and not brief.script
        and duration_policy
        and duration_policy.editable_speed_adjustment
        and _duration_exceeded(prep, first)
    ):
        requested = speed * first.duration_us / prep.budget.target_us
        if 0.75 <= requested <= 1.25 and abs(requested / speed - 1) <= _MAX_SPEED_ADJUSTMENT:
            adjusted = render(f"{work}/adjusted", requested)
            calibration = {
                "originalDurationUs": first.duration_us,
                "originalSpeed": speed,
                "adjustedSpeed": requested,
            }
            if abs(adjusted.manifest.duration_us - prep.budget.target_us) < abs(
                first.duration_us - prep.budget.target_us
            ):
                artifacts = adjusted
    validation = _measure(pipeline, artifacts)
    notes = list(artifacts.manifest.diagnostics)
    if not generated and speech is None:
        notes.append(
            diagnostic(
                "audio.editorial.absent",
                "La pista se alineó a su transcripción y requiere revisión editorial.",
            )
        )
    if artifacts.captions is not None:
        covered = {identifier for cue in artifacts.captions.cues for identifier in cue.word_ids}
        if any(
            word.status == "aligned" and word.word_id not in covered
            for word in artifacts.alignment.words
        ):
            notes.append(
                diagnostic(
                    "audio.captions.coverage",
                    "Hay palabras alineadas fuera de las reglas de subtitulado.",
                )
            )
    blocked_review = (
        validation.coverage < 0.90
        or validation.clipped_samples > 0
        or validation.peak_dbfs == -200
        or validation.duration_delta_us > 100_000
        or any(
            note.code
            in {"audio.script.mismatch", "audio.asr.unavailable", "audio.editorial.absent"}
            for note in notes
        )
        or (artifacts.captions is not None and not artifacts.captions.cues)
    )
    if blocked_review:
        notes.append(
            diagnostic("audio.validation.review", "La validación acústica requiere revisión.")
        )
    if tracks and not mixes:
        notes.append(
            diagnostic(
                "audio.mix.disabled", "El brief conserva las pistas con mezcla deshabilitada."
            )
        )
    outside = _duration_exceeded(prep, artifacts.manifest)
    if outside:
        notes.append(
            diagnostic(
                "audio.duration.outside-tolerance",
                "La duración medida queda fuera de la tolerancia.",
            )
        )
    status = (
        "BLOCKED_DURATION"
        if outside and strict
        else "BLOCKED_REVIEW"
        if blocked_review
        else "READY"
    )
    if on_artifacts is not None:
        on_artifacts(artifacts)
    return NarrationTimeline.model_validate(
        base
        | {
            "durationUs": artifacts.manifest.duration_us,
            "status": status,
            "manifest": artifacts.manifest.wire(),
            "alignment": artifacts.alignment.wire(),
            **({"captionPlan": artifacts.captions.wire()} if artifacts.captions else {}),
            **({"calibration": calibration} if calibration else {}),
            "acoustics": validation.wire(),
            "diagnostics": [note.wire() for note in notes],
        }
    )
