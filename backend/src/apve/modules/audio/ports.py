from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from apve.shared_kernel.contracts import ModelReference, VoiceProfile


@dataclass(frozen=True, slots=True)
class SpeechSegment:
    text: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class MeasuredWord:
    text: str
    start_us: int | None
    end_us: int | None
    confidence: float | None = None


class TTSProvider(Protocol):
    def profile(self, voice_id: str | None) -> VoiceProfile: ...

    def synthesize(self, text: str, output: Path, profile: VoiceProfile) -> None: ...


class TranscriptionProvider(Protocol):
    @property
    def reference(self) -> ModelReference: ...

    def transcribe(self, audio: Path, language: str) -> list[SpeechSegment]: ...


class ForcedAlignmentProvider(Protocol):
    @property
    def reference(self) -> ModelReference: ...

    def align(
        self, audio: Path, language: str, segments: list[SpeechSegment]
    ) -> list[MeasuredWord]: ...


class AudioStorage(Protocol):
    def path(self, uri: str) -> Path: ...

    def verify(self, uri: str, expected_sha: str, expected_size: int) -> Path: ...


class MediaProvider(Protocol):
    sample_rate: int

    def prepare(self, source: Path, output: Path) -> tuple[int, int]: ...

    def mix(self, voice: Path, tracks: list[Path], output: Path) -> None: ...
