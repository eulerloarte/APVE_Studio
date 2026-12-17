import hashlib
import math
import shutil
import wave
from pathlib import Path

import pytest

from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.adapters import FFmpegMedia, PiperTTS
from apve.modules.audio.application import AudioPipeline
from apve.modules.audio.domain import AudioError, normalize_spanish
from apve.modules.audio.ports import MeasuredWord, SpeechSegment
from apve.modules.audio.public import AlignmentCorrection, SegmentScript, correct_alignment
from apve.shared_kernel.contracts import ArtifactReference, ModelReference, VoiceProfile


class Transcriber:
    reference = ModelReference.model_validate({"id": "test-asr", "version": "1"})

    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: Path, language: str) -> list[SpeechSegment]:
        self.calls += 1
        return [SpeechSegment("Ahora 30% datos", 0.2, 0.8)]


class Aligner:
    reference = ModelReference.model_validate({"id": "test-aligner", "version": "1"})

    def __init__(self, omit: str | None = None) -> None:
        self.omit = omit
        self.calls: list[list[SpeechSegment]] = []

    def align(
        self, audio: Path, language: str, segments: list[SpeechSegment]
    ) -> list[MeasuredWord]:
        self.calls.append(segments)
        return [
            MeasuredWord(
                word.spoken,
                round(item.start * 1_000_000) + 50_000 + index * 100_000,
                round(item.start * 1_000_000) + 100_000 + index * 100_000,
                0.9,
            )
            for item in segments
            for index, word in enumerate(normalize_spanish(item.text).words)
            if word.spoken != self.omit
        ]


class SceneTTS(PiperTTS):
    def __init__(self, models: Path) -> None:
        super().__init__(models)
        self.calls: list[str] = []

    def synthesize(self, text: str, output: Path, profile: VoiceProfile) -> None:
        self.calls.append(text)
        frames = 5_512 if len(self.calls) == 1 else 11_025
        sample = bytes((len(self.calls), 0))
        with wave.open(str(output), "wb") as voice:
            voice.setparams((1, 2, 22_050, frames, "NONE", "not compressed"))
            voice.writeframes(sample * frames)


def _source(storage: LocalStorage) -> ArtifactReference:
    uri = "audio/source.wav"
    path = storage.path(uri)
    path.parent.mkdir()
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 22_050, 22_050, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x00" * 22_050)
    source = path.read_bytes()
    return ArtifactReference.model_validate(
        {
            "id": "source",
            "uri": uri,
            "byteSize": len(source),
            "mediaType": "audio/wav",
            "sha256": hashlib.sha256(source).hexdigest(),
        }
    )


def test_numbers_preserve_written_offsets() -> None:
    normalized = normalize_spanish("Ya van 30%, ahora 7,5%. Ahora.")
    percentage = normalized.words[2]
    assert percentage.original == "30%"
    assert percentage.spoken == "treinta por ciento"
    assert (
        normalized.spoken[percentage.normalized_start : percentage.normalized_end]
        == "treinta por ciento"
    )
    assert "siete coma cinco por ciento" in normalized.spoken


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
def test_known_script_preserves_repeated_word_occurrences_and_avoids_asr(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    asr = Transcriber()
    pipeline = AudioPipeline(storage, PiperTTS(tmp_path), asr, Aligner(), FFmpegMedia())
    source = _source(storage)
    plan = (SegmentScript("introduccion", "Ahora."), SegmentScript("resultado", "Ahora, 30%."))
    result = pipeline.align("jobs/known", source, "es", "Ahora. Ahora, 30%.", scene_scripts=plan)
    assert asr.calls == 0
    assert result.manifest.method == "forced"
    assert result.manifest.alignment.id == result.alignment.id
    assert result.manifest.captions is not None and result.captions is not None
    assert result.manifest.captions.id == result.captions.id
    assert [word.word_id for word in result.alignment.words] == [
        "introduccion-w1",
        "resultado-w1",
        "resultado-w2",
    ]
    assert result.alignment.words[0].start_us != result.alignment.words[1].start_us
    assert result.alignment.words[2].start_us == 250_000
    assert result.alignment.words[2].end_us == 500_000
    assert "30%" in result.captions.cues[-1].text
    second = pipeline.align("jobs/retried", source, "es", "Ahora. Ahora, 30%.", scene_scripts=plan)
    assert result.manifest.voice.id != second.manifest.voice.id
    assert result.manifest.voice.sha256 == second.manifest.voice.sha256


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
def test_generated_plan_voice_aligns_with_exact_scene_clock_and_legacy_fallback(
    tmp_path: Path,
) -> None:
    storage = LocalStorage(tmp_path)
    tts = SceneTTS(tmp_path)
    aligner = Aligner()
    pipeline = AudioPipeline(storage, tts, Transcriber(), aligner, FFmpegMedia())
    scenes = (SegmentScript("inicio", "Ahora."), SegmentScript("cierre", "Ahora, datos."))
    source = pipeline.generate("jobs/generated", None, None, scene_scripts=scenes)
    assert tts.calls == ["ahora.", "ahora, datos."]
    with wave.open(str(storage.path(source.uri))) as voice:
        assert voice.getnframes() == 16_537
        assert voice.readframes(5_512) == b"\x01\x00" * 5_512
        assert voice.readframes(11_025) == b"\x02\x00" * 11_025
    result = pipeline.align(
        "jobs/aligned", source, "es", None, generated=True, scene_scripts=scenes
    )
    assert result.manifest.original_script == "Ahora.\nAhora, datos."
    assert [item.id for item in result.alignment.segments] == ["inicio", "cierre"]
    assert len(aligner.calls[0]) == 2
    first, second = aligner.calls[0]
    assert (first.start, first.end, second.start) == (0, 5_512 / 22_050, 5_512 / 22_050)
    assert math.isclose(second.end, 16_537 / 22_050, abs_tol=0.0001)
    assert result.alignment.words[1].start_us == 299_977
    original = "  Ahora. \r\nAhora, datos. "
    distributed = pipeline.align(
        "jobs/literal-aligned",
        source,
        "es",
        None,
        generated=True,
        scene_scripts=scenes,
        original_script=original,
    )
    assert distributed.manifest.original_script == original
    assert [segment.id for segment in distributed.alignment.segments] == ["inicio", "cierre"]

    with pytest.raises(AudioError, match="no coinciden con la voz y el plan guardados"):
        pipeline.align(
            "jobs/wrong-plan", source, "es", None, generated=True, scene_scripts=scenes[::-1]
        )

    explicit = pipeline.align("jobs/explicit", source, "es", "Solo datos.", generated=True)
    assert explicit.manifest.original_script == "Solo datos."
    assert [item.text for item in aligner.calls[-1]] == ["solo datos."]

    previous = pipeline.generate("jobs/legacy", "Ahora.\nAhora, datos.", None)
    pipeline.align("jobs/realigned", previous, "es", None, generated=True, scene_scripts=scenes)
    assert [item.text for item in aligner.calls[-1]] == ["ahora.\nahora, datos."]


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
def test_asr_fallback_retains_unaligned_script_words_explicitly(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    asr = Transcriber()
    pipeline = AudioPipeline(storage, PiperTTS(tmp_path), asr, Aligner("falta"), FFmpegMedia())
    source = _source(storage)
    result = pipeline.align("jobs/reconciled", source, "es", "Ahora 30% falta datos.")
    assert asr.calls == 1
    assert result.manifest.method == "asr-aligned"
    assert result.manifest.original_script == "Ahora 30% falta datos."
    missing = result.alignment.words[2]
    assert (missing.original, missing.start_us, missing.end_us, missing.status) == (
        "falta",
        None,
        None,
        "unaligned",
    )
    assert "audio.words.unaligned" in {note.code for note in result.manifest.diagnostics}
    with pytest.raises(AudioError, match="orden del plan"):
        pipeline.align(
            "jobs/bad-plan",
            source,
            "es",
            "Ahora 30% falta datos.",
            scene_scripts=(SegmentScript("escena", "dato inexistente"),),
        )


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
def test_versioned_correction_keeps_the_voice_and_old_timestamps(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    pipeline = AudioPipeline(storage, PiperTTS(tmp_path), Transcriber(), Aligner(), FFmpegMedia())
    original = pipeline.align("jobs/original", _source(storage), "es", "Ahora 30%.")
    original_uri = original.references[-1].uri
    original_alignment = storage.path(original.manifest.alignment.uri)
    original_bytes = original_alignment.read_bytes()
    word = original.alignment.words[-1]
    assert (word.start_us, word.end_us) == (150_000, 400_000)
    changed = correct_alignment(
        storage,
        original_uri,
        "corrections/v2",
        1,
        (AlignmentCorrection(word.word_id, 160_000, 405_000),),
    )
    assert changed.manifest.method == "manual"
    assert changed.captions is not None
    assert changed.alignment.revision == changed.captions.revision == 2
    assert changed.alignment.id != original.alignment.id
    assert changed.manifest.voice == original.manifest.voice
    assert changed.captions.cues[-1].end_us == 405_000
    assert changed.alignment.words[-1].confidence is None
    assert original_alignment.read_bytes() == original_bytes
    with pytest.raises(AudioError, match="revisión de alineación cambió"):
        correct_alignment(
            storage,
            changed.references[-1].uri,
            "corrections/stale",
            1,
            (AlignmentCorrection(word.word_id, 170_000, 410_000),),
        )
    with pytest.raises(AudioError, match="orden"):
        correct_alignment(
            storage,
            original_uri,
            "corrections/invalid",
            1,
            (AlignmentCorrection(word.word_id, 0, 300_000),),
        )
