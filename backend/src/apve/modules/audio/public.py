import os
from importlib.util import find_spec
from pathlib import Path
from shutil import which

from fastapi import APIRouter

from apve.shared_kernel.contracts import VoiceProfile

from .adapters import FFmpegMedia, PiperTTS, WhisperXAlignment, WhisperXTranscription
from .application import AudioArtifacts as AudioArtifacts
from .application import AudioPipeline
from .correction import AlignmentCorrection as AlignmentCorrection
from .correction import correct_alignment as correct_alignment
from .domain import AudioError as AudioError
from .domain import ProviderUnavailable as ProviderUnavailable
from .http import voice_routes
from .models import ASR_MODEL, CTC_MODEL, PIPER_VOICES, ModelFiles
from .narration import measure_narration as measure_narration
from .narration import prepare_narration as prepare_narration
from .ports import AudioStorage
from .preview import synthesize_preview
from .scene_voice import SegmentScript as SegmentScript
from .subtitle_review import (
    SubtitleReview as SubtitleReview,
)
from .subtitle_review import (
    SubtitleReviewConflict as SubtitleReviewConflict,
)
from .subtitle_review import (
    SubtitleReviewEdit as SubtitleReviewEdit,
)
from .subtitle_review import (
    SubtitleReviewSource as SubtitleReviewSource,
)
from .subtitle_review import (
    read_subtitle_review as read_subtitle_review,
)
from .subtitle_review import (
    write_subtitle_review as write_subtitle_review,
)


def _models() -> Path:
    repository = Path(__file__).resolve().parents[5]
    return (repository / os.environ.get("APVE_AUDIO_MODELS_DIR", "var/models")).resolve()


def list_voices() -> list[VoiceProfile]:
    tts = PiperTTS(_models())
    return [tts.profile(voice.id) for voice in PIPER_VOICES]


def known_voice(identifier: str | None) -> bool:
    return any(voice.id == identifier for voice in PIPER_VOICES)


def audio_worker_availability() -> dict[str, object]:
    cache = _models()

    def installed(model: ModelFiles) -> bool:
        return all(
            (path := model.location(cache) / item.filename).is_file() and os.access(path, os.R_OK)
            for item in model.files
        )

    alignment = (
        which("ffmpeg")
        and which("ffprobe")
        and find_spec("whisperx") is not None
        and installed(CTC_MODEL)
        and (cache / "nltk/tokenizers/punkt_tab/spanish").is_dir()
    )
    return {
        "checks": {
            "audio.generate": None if find_spec("piper") else "AUDIO_PIPER_UNAVAILABLE",
            "audio.align": None if alignment else "AUDIO_ENGINE_UNAVAILABLE",
        },
        "voices": [voice.id for voice in PIPER_VOICES if installed(voice)],
        "transcription": installed(ASR_MODEL),
    }


def audio_router() -> APIRouter:
    return voice_routes(list_voices, _preview_wav)


def _preview_wav(voice_id: str, text: str) -> bytes:
    return synthesize_preview(PiperTTS(_models()), voice_id, text)


def build_audio_pipeline(storage: AudioStorage, models: Path | None = None) -> AudioPipeline:
    cache = models if models is not None else _models()
    return AudioPipeline(
        storage,
        PiperTTS(cache),
        WhisperXTranscription(cache),
        WhisperXAlignment(cache),
        FFmpegMedia(),
    )
