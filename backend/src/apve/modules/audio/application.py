from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Literal, TypedDict

from apve.shared_kernel.contracts import (
    ArtifactReference,
    AudioManifest,
    CaptionPreferences,
    CaptionTrack,
    Diagnostic,
    SpeechWord,
    VoiceProfile,
    WordAlignment,
)

from .domain import AudioError, NormalizedScript, ProviderUnavailable, normalize_spanish
from .ports import (
    AudioStorage,
    ForcedAlignmentProvider,
    MeasuredWord,
    MediaProvider,
    SpeechSegment,
    TranscriptionProvider,
    TTSProvider,
)
from .scene_voice import (
    SegmentScript,
    create_voice_index,
    read_voice_index,
    scene_script,
    synthesize_scenes,
    voice_index_path,
)

type Method = Literal["forced", "asr-aligned"]


@dataclass(frozen=True, slots=True)
class AudioArtifacts:
    manifest: AudioManifest
    alignment: WordAlignment
    captions: CaptionTrack | None
    references: tuple[ArtifactReference, ...]


@dataclass(frozen=True, slots=True)
class _WordRange:
    id: str
    start: int
    end: int


def diagnostic(
    code: str, message: str, severity: Literal["info", "warning", "error"] = "warning"
) -> Diagnostic:
    return Diagnostic.model_validate({"code": code, "message": message, "severity": severity})


def artifact_reference(
    path: Path, uri: str, artifact_id: str, media_type: str
) -> ArtifactReference:
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return ArtifactReference.model_validate(
        {
            "id": artifact_id,
            "uri": uri,
            "sha256": digest,
            "byteSize": path.stat().st_size,
            "mediaType": media_type,
        }
    )


def write_audio_document(value: dict[str, object], output: Path) -> None:
    output.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )


def artifact_identifier(uri: str, kind: str) -> str:
    return f"{kind}:{hashlib.sha256(uri.encode()).hexdigest()[:32]}"


def _speech_key(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())


def _measure_script(
    script: NormalizedScript,
    measured: list[MeasuredWord],
    duration_us: int,
    provenance: str,
) -> list[dict[str, object]]:
    model_words = [(key, word) for word in measured if (key := _speech_key(word.text))]
    wire_words: list[dict[str, object]] = []
    token_keys = [_speech_key(token) for word in script.words for token in word.spoken.split()]
    matcher = SequenceMatcher(None, token_keys, [key for key, _ in model_words], autojunk=False)
    positions = {
        block.a + i: model_words[block.b + i][1]
        for block in matcher.get_matching_blocks()
        for i in range(block.size)
    }
    cursor = 0
    recent_start = 0
    recent_end = 0
    for index, source in enumerate(script.words):
        count = len(source.spoken.split())
        tokens = [positions.get(position) for position in range(cursor, cursor + count)]
        cursor += count
        word: dict[str, object] = {
            "position": index,
            "original": source.original,
            "normalized": source.spoken,
            "startUs": None,
            "endUs": None,
            "status": "unaligned",
            "provenance": provenance,
        }
        present = [token for token in tokens if token is not None]
        if len(present) == count:
            starts = [item.start_us for item in present if item.start_us is not None]
            ends = [item.end_us for item in present if item.end_us is not None]
            if (
                len(starts) == len(ends) == count
                and starts == sorted(starts)
                and ends == sorted(ends)
                and recent_start <= starts[0] < ends[-1] <= duration_us
                and recent_end <= ends[-1]
                and all(start < end for start, end in zip(starts, ends, strict=True))
            ):
                recent_start, recent_end = starts[0], ends[-1]
                word.update({"startUs": recent_start, "endUs": recent_end, "status": "aligned"})
                confidence = [item.confidence for item in present if item.confidence is not None]
                if len(confidence) == count:
                    word["confidence"] = sum(confidence) / count
        wire_words.append(word)
    return wire_words


def _coverage(words: list[dict[str, object]]) -> tuple[float, float | None]:
    aligned = [word for word in words if word["status"] == "aligned"]
    confidence = [score for word in aligned if isinstance(score := word.get("confidence"), float)]
    return len(aligned) / len(words), median(confidence) if confidence else None


def _ranges(script: NormalizedScript, scene_scripts: tuple[SegmentScript, ...]) -> list[_WordRange]:
    tokens: list[str] = []
    token_bounds = [0]
    for word in script.words:
        tokens.extend(word.spoken.split())
        token_bounds.append(len(tokens))
    bounds = {token: position for position, token in enumerate(token_bounds)}
    identifiers = {scene.id for scene in scene_scripts}
    if len(identifiers) != len(scene_scripts):
        raise AudioError("El plan tiene dos segmentos narrados con el mismo identificador.")
    ranges: list[_WordRange] = []
    part_number = 1

    def add_unassigned(start: int, end: int) -> None:
        nonlocal part_number
        for offset in range(start, end, 100):
            prefix = "audio-part-" if scene_scripts else "s"
            while f"{prefix}{part_number}" in identifiers:
                part_number += 1
            ranges.append(_WordRange(f"{prefix}{part_number}", offset, min(end, offset + 100)))
            part_number += 1

    cursor = 0
    for scene in scene_scripts:
        expectation = [
            token for word in normalize_spanish(scene.text).words for token in word.spoken.split()
        ]
        for start in token_bounds[cursor:-1]:
            end = start + len(expectation)
            if end in bounds and tokens[start:end] == expectation:
                first_word = bounds[start]
                after_word = bounds[end]
                if after_word - first_word > 500:
                    raise AudioError(f"La escena {scene.id} supera 500 palabras narradas.")
                add_unassigned(cursor, first_word)
                ranges.append(_WordRange(scene.id, first_word, after_word))
                cursor = after_word
                break
        else:
            raise AudioError(
                f"La narración de la escena {scene.id} no aparece en el guion en el orden del plan."
            )
    add_unassigned(cursor, len(script.words))
    return ranges


def _segments(
    script: NormalizedScript,
    words: list[dict[str, object]],
    language: str,
    scene_scripts: tuple[SegmentScript, ...],
    word_metadata: list[SpeechWord] | None = None,
) -> list[dict[str, object]]:
    segments: list[dict[str, object]] = []
    if word_metadata:
        ranges: list[_WordRange] = []
        start = 0
        for identifier, group in groupby(word_metadata, key=lambda item: item.scene_id):
            end = start + sum(1 for _ in group)
            ranges.append(_WordRange(identifier, start, end))
            start = end
    else:
        ranges = _ranges(script, scene_scripts)
    for span in ranges:
        group = words[span.start : span.end]
        id_prefix = span.id if len(span.id) <= 120 else artifact_identifier(span.id, "w")
        for index, word in enumerate(group, 1):
            word["wordId"] = (
                word_metadata[span.start + index - 1].id
                if word_metadata
                else f"{id_prefix}-w{index}"
            )
            word["segmentId"] = span.id
        aligned = [word for word in group if word["status"] == "aligned"]
        offset_start = script.words[span.start].original_start
        offset_end = script.words[span.end - 1].original_end
        segments.append(
            {
                "schemaVersion": "1.0.0",
                "id": span.id,
                "text": script.original[offset_start:offset_end],
                "startUs": aligned[0]["startUs"] if aligned else None,
                "endUs": aligned[-1]["endUs"] if aligned else None,
                "wordIds": [word["wordId"] for word in group],
                "language": language,
            }
        )
    return segments


class _Caption(TypedDict):
    id: str
    wordIds: list[str]
    text: str
    startUs: int
    endUs: int


def build_caption_track(
    alignment: WordAlignment,
    script: NormalizedScript,
    identifier: str,
    *,
    preferences: CaptionPreferences | None = None,
) -> CaptionTrack:
    cues: list[_Caption] = []
    limit = preferences.max_characters if preferences and preferences.max_characters else 42
    prior_word = None
    style = dict(preferences.style or {}) if preferences else {}
    if preferences and preferences.position:
        style["position"] = preferences.position
    for word in alignment.words:
        if word.start_us is None or word.end_us is None:
            continue
        position = word.position
        original = script.words[position]
        next_start = (
            script.words[position + 1].original_start
            if position + 1 < len(script.words)
            else len(script.original)
        )
        text = script.original[original.original_start : next_start].strip()
        if preferences and len(text) > limit:
            continue
        previous = cues[-1] if cues else None
        if previous is not None:
            previous_start = previous["startUs"]
            previous_end = previous["endUs"]
            combined = f"{previous['text']} {text}"
            if (
                word.start_us <= previous_end + 450_000
                and word.end_us - previous_start <= 2_800_000
                and len(combined) <= limit
                and (
                    preferences is None
                    or (
                        prior_word is not None
                        and prior_word.position + 1 == position
                        and prior_word.segment_id == word.segment_id
                    )
                )
            ):
                previous["wordIds"].append(word.word_id)
                previous["text"] = combined
                previous["endUs"] = word.end_us
                prior_word = word
                continue
            if word.start_us < previous_end:
                if word.start_us == previous_start:
                    continue
                previous["endUs"] = word.start_us
        cues.append(
            {
                "id": f"c{len(cues) + 1}",
                "wordIds": [word.word_id],
                "text": text,
                "startUs": word.start_us,
                "endUs": word.end_us,
            }
        )
        prior_word = word
    return CaptionTrack.model_validate(
        {
            "schemaVersion": "1.0.0",
            "id": identifier,
            "language": alignment.language,
            "cues": cues,
            "revision": 1,
            "alignmentId": alignment.id,
            **({"style": style} if style else {}),
        }
    )


class AudioPipeline:
    def __init__(
        self,
        storage: AudioStorage,
        tts: TTSProvider,
        transcriber: TranscriptionProvider,
        aligner: ForcedAlignmentProvider,
        media: MediaProvider,
    ) -> None:
        self.storage = storage
        self.tts = tts
        self.transcriber = transcriber
        self.aligner = aligner
        self.media = media

    def _voice_profile(self, voice_id: str | None, speed: float | None) -> VoiceProfile:
        profile = self.tts.profile(voice_id)
        if speed is None:
            return profile
        parameters = (profile.parameters or {}) | {"volume": 0.85}
        return VoiceProfile.model_validate(
            profile.wire() | {"speed": speed, "parameters": parameters}
        )

    def generate(
        self,
        work: str,
        script: str | None,
        voice_id: str | None,
        *,
        scene_scripts: tuple[SegmentScript, ...] = (),
        speed: float | None = None,
    ) -> ArtifactReference:
        uri = f"{work}/voice.wav"
        output = self.storage.path(uri)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".audio-", dir=output.parent) as scratch:
            temporary = Path(scratch) / output.name
            ranges = None
            if script is None:
                profile = self._voice_profile(voice_id, speed)
                ranges = synthesize_scenes(
                    scene_scripts, temporary, self.tts, voice_id, profile=profile
                )
            else:
                normalized = normalize_spanish(script)
                self.tts.synthesize(
                    normalized.spoken, temporary, self._voice_profile(voice_id, speed)
                )
            reference = artifact_reference(
                temporary, uri, artifact_identifier(uri, "voice-source"), "audio/wav"
            )
            if ranges is not None:
                sample_rate, windows = ranges
                index = create_voice_index(reference, scene_scripts, sample_rate, windows)
                staged = voice_index_path(temporary)
                staged.write_text(index.model_dump_json(), encoding="utf-8")
                staged.replace(voice_index_path(output))
            temporary.replace(output)
        return reference

    def _timeline(
        self,
        narration: Path,
        language: str,
        script: str | None,
        duration: int,
        windows: list[SpeechSegment] | None = None,
        *,
        prepared_script: NormalizedScript | None = None,
        check_correspondence: bool = False,
    ) -> tuple[NormalizedScript, list[dict[str, object]], Method, list[Diagnostic], str | None]:
        diagnostics: list[Diagnostic] = []
        original = prepared_script or (normalize_spanish(script) if script else None)
        forced: list[dict[str, object]] = []
        adequate = False
        if original is not None:
            raw = self.aligner.align(
                narration,
                language,
                windows
                if windows is not None
                else [SpeechSegment(original.spoken, 0, duration / 1_000_000)],
            )
            forced = _measure_script(original, raw, duration, "whisperx:ctc:known-script")
            coverage, confidence = _coverage(forced)
            adequate = coverage >= 0.9 and (confidence is None or confidence >= 0.45)
            if adequate and not check_correspondence:
                return original, forced, "forced", diagnostics, None
            if not adequate:
                diagnostics.append(
                    diagnostic(
                        "audio.forced.low-coverage", "Se requiere revisar el guion frente a la voz."
                    )
                )
        try:
            recognized = self.transcriber.transcribe(narration, language)
        except ProviderUnavailable:
            if original is None:
                raise
            diagnostics.append(
                diagnostic(
                    "audio.asr.unavailable", "Falta el modelo ASR local para revisar el guion."
                )
            )
            return original, forced, "forced", diagnostics, None
        except AudioError:
            if original is None or not check_correspondence:
                raise
            diagnostics.append(diagnostic("audio.script.mismatch", "El ASR no reconoció el guion."))
            return original, forced, "forced", diagnostics, None
        try:
            transcript = normalize_spanish(" ".join(segment.text for segment in recognized))
        except AudioError:
            if original is None or not check_correspondence:
                raise
            diagnostics.append(diagnostic("audio.script.mismatch", "El ASR no reconoció palabras."))
            return original, forced, "forced", diagnostics, None
        if original is not None and check_correspondence:
            expected = [
                _speech_key(token) for word in original.words for token in word.spoken.split()
            ]
            actual = [
                _speech_key(token) for word in transcript.words for token in word.spoken.split()
            ]
            match = SequenceMatcher(None, expected, actual, autojunk=False).ratio()
            if match < 0.80:
                diagnostics.append(
                    diagnostic(
                        "audio.script.mismatch",
                        f"Correspondencia léxica frente al ASR: {match:.1%}.",
                    )
                )
            if adequate or windows is not None:
                return original, forced, "forced", diagnostics, transcript.original
        segments = [
            SpeechSegment(
                normalize_spanish(segment.text).spoken,
                segment.start,
                min(segment.end, duration / 1_000_000),
            )
            for segment in recognized
            if segment.start < duration / 1_000_000
        ]
        if not segments:
            raise AudioError("La transcripción está fuera del intervalo de voz.")
        raw = self.aligner.align(narration, language, segments)
        adopted = original or transcript
        measured = _measure_script(adopted, raw, duration, "whisperx:ctc:transcript")
        if original is not None:
            diagnostics.append(
                diagnostic(
                    "audio.script.reconciled",
                    "Se preservó el guion y se comparó con el ASR.",
                    "info",
                )
            )
        return adopted, measured, "asr-aligned", diagnostics, transcript.original

    def align(
        self,
        work: str,
        source: ArtifactReference,
        language: str,
        script: str | None,
        *,
        voice_id: str | None = None,
        generated: bool = False,
        mixes: tuple[ArtifactReference, ...] = (),
        target_duration_us: int | None = None,
        scene_scripts: tuple[SegmentScript, ...] = (),
        original_script: str | None = None,
        prepared_script: NormalizedScript | None = None,
        word_metadata: list[SpeechWord] | None = None,
        caption_preferences: CaptionPreferences | None = None,
        speed: float | None = None,
        check_correspondence: bool = False,
    ) -> AudioArtifacts:
        def verified(reference: ArtifactReference) -> Path:
            if reference.byte_size is None:
                raise AudioError("La referencia de audio debe incluir el tamaño verificado.")
            return self.storage.verify(reference.uri, reference.sha256, reference.byte_size)

        source_path = verified(source)
        destination = self.storage.path(f"{work}/audio.json").parent
        destination.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".audio-", dir=destination) as scratch:
            directory = Path(scratch)
            narration = directory / "narration.wav"
            source_duration, duration = self.media.prepare(source_path, narration)
            if target_duration_us is not None and duration > target_duration_us + 100_000:
                raise AudioError(
                    "La voz supera la duración solicitada. Ajusta el guion o la velocidad y produce de nuevo."
                )
            windows = None
            if generated and script is None and scene_scripts:
                script = (
                    original_script if original_script is not None else scene_script(scene_scripts)
                )
                index = read_voice_index(source_path)
                if index is not None:
                    windows = index.speech_segments(source, source_path, scene_scripts, duration)
            speech, words, method, notes, asr_transcript = self._timeline(
                narration,
                language,
                script,
                duration,
                windows,
                prepared_script=prepared_script,
                check_correspondence=check_correspondence,
            )
            coverage, confidence = _coverage(words)
            if coverage < 1:
                notes.append(
                    diagnostic(
                        "audio.words.unaligned",
                        f"Cobertura alineada: {coverage:.1%}. Los tiempos restantes son nulos.",
                    )
                )
            voice_uri = f"{work}/narration.wav"
            voice = artifact_reference(
                narration, voice_uri, artifact_identifier(voice_uri, "voice-processed"), "audio/wav"
            )
            alignment_uri = f"{work}/alignment.json"
            alignment_id = artifact_identifier(alignment_uri, "alignment")
            alignment = WordAlignment.model_validate(
                {
                    "schemaVersion": "1.0.0",
                    "id": alignment_id,
                    "language": language,
                    "audioHash": voice.sha256,
                    "durationUs": duration,
                    "segments": _segments(speech, words, language, scene_scripts, word_metadata),
                    "words": words,
                    "diagnostics": [note.wire() for note in notes],
                    "revision": 1,
                }
            )
            caption_uri = f"{work}/captions.json"
            caption_id = artifact_identifier(caption_uri, "captions")
            write_audio_document(alignment.wire(), directory / "alignment.json")
            alignment_ref = artifact_reference(
                directory / "alignment.json",
                alignment_uri,
                alignment_id,
                "application/json",
            )
            captions = None
            captions_ref = None
            if caption_preferences is None or caption_preferences.enabled is not False:
                captions = build_caption_track(
                    alignment, speech, caption_id, preferences=caption_preferences
                )
                write_audio_document(captions.wire(), directory / "captions.json")
                captions_ref = artifact_reference(
                    directory / "captions.json", caption_uri, caption_id, "application/json"
                )
            parameters: dict[str, object] = {
                "coverage": coverage,
                "asrUsed": asr_transcript is not None,
                "timeUnit": "microseconds",
                "normalizationOffsets": "unicode-code-points",
            }
            if confidence is not None:
                parameters["medianReportedConfidence"] = confidence
            manifest_uri = f"{work}/audio.json"
            manifest_id = artifact_identifier(manifest_uri, "audio-manifest")
            manifest_values: dict[str, object] = {
                "schemaVersion": "1.0.0",
                "id": manifest_id,
                "source": source.wire(),
                "voice": voice.wire(),
                "durationUs": duration,
                "sampleRate": self.media.sample_rate,
                "channels": 1,
                "language": language,
                "method": method,
                "alignment": alignment_ref.wire(),
                "diagnostics": [note.wire() for note in notes],
                "alignmentModel": self.aligner.reference.wire(),
                "normalizedScript": speech.spoken,
                "parameters": parameters,
                "timeMap": [
                    {
                        "sourceStartUs": 0,
                        "sourceEndUs": source_duration,
                        "voiceStartUs": 0,
                        "voiceEndUs": duration,
                    }
                ],
                "normalizationMap": [
                    {
                        "originalStart": word.original_start,
                        "originalEnd": word.original_end,
                        "normalizedStart": word.normalized_start,
                        "normalizedEnd": word.normalized_end,
                    }
                    for word in speech.words
                ],
            }
            if script is not None:
                manifest_values["originalScript"] = script
            if generated:
                manifest_values["voiceProfile"] = self._voice_profile(voice_id, speed).wire()
            if asr_transcript is not None:
                parameters["asrTranscript"] = asr_transcript
                manifest_values["asrModel"] = self.transcriber.reference.wire()
            reference_list = [voice, alignment_ref]
            if captions_ref is not None:
                manifest_values["captions"] = captions_ref.wire()
                reference_list.append(captions_ref)
            if mixes:
                self.media.mix(
                    narration, [verified(track) for track in mixes], directory / "mix.wav"
                )
                mix_uri = f"{work}/mix.wav"
                mix = artifact_reference(
                    directory / "mix.wav",
                    mix_uri,
                    artifact_identifier(mix_uri, "audio-mix"),
                    "audio/wav",
                )
                manifest_values.update(
                    {"mix": mix.wire(), "mixSources": [track.wire() for track in mixes]}
                )
                reference_list.append(mix)
            manifest = AudioManifest.model_validate(manifest_values)
            write_audio_document(manifest.wire(), directory / "audio.json")
            reference_list.append(
                artifact_reference(
                    directory / "audio.json",
                    manifest_uri,
                    manifest_id,
                    "application/json",
                )
            )
            for reference in reference_list:
                next_path = self.storage.path(reference.uri)
                (directory / next_path.name).replace(next_path)
        return AudioArtifacts(manifest, alignment, captions, tuple(reference_list))
