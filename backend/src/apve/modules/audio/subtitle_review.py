from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from apve.shared_kernel.contracts import ArtifactReference, CaptionTrack, WordAlignment

from .application import write_audio_document
from .domain import AudioError
from .ports import AudioStorage


class SubtitleReviewConflict(AudioError):
    """The execution or revision has changed since the editor loaded its snapshot."""


class SubtitleReview(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    revision: Annotated[int, Field(ge=0)]
    execution_version: Annotated[int, Field(alias="executionVersion", ge=1)]
    caption_track: Annotated[CaptionTrack, Field(alias="captionTrack")]


class SubtitleReviewEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_revision: Annotated[int, Field(alias="expectedRevision", ge=0, strict=True)]
    execution_version: Annotated[int, Field(alias="executionVersion", ge=1, strict=True)]
    caption_track: Annotated[CaptionTrack, Field(alias="captionTrack")]


@dataclass(frozen=True, slots=True)
class SubtitleReviewSource:
    production_id: UUID
    execution_version: int
    captions: ArtifactReference
    alignment: ArtifactReference


def _read_artifact(storage: AudioStorage, reference: ArtifactReference) -> bytes:
    if reference.byte_size is None:
        raise AudioError("El artefacto de audio carece de un tamaño verificable.")
    return storage.verify(reference.uri, reference.sha256, reference.byte_size).read_bytes()


def _directory(storage: AudioStorage, source: SubtitleReviewSource) -> Path:
    uri = f"subtitle-reviews/{source.production_id}/{source.execution_version}/review.json"
    return storage.path(uri).parent


def _latest_review(directory: Path) -> SubtitleReview | None:
    if not directory.exists():
        return None
    names = (entry.name for entry in directory.iterdir() if entry.name.isdecimal())
    revision = max(map(int, names), default=0)
    if revision == 0:
        return None
    latest = SubtitleReview.model_validate_json(
        (directory / str(revision) / "review.json").read_bytes()
    )
    if latest.revision != revision:
        raise AudioError("El archivo no corresponde al número de revisión de subtítulos.")
    return latest


def read_subtitle_review(storage: AudioStorage, source: SubtitleReviewSource) -> SubtitleReview:
    latest = _latest_review(_directory(storage, source))
    if latest is not None:
        if (
            latest.execution_version != source.execution_version
            or latest.caption_track.id != source.captions.id
        ):
            raise AudioError("La revisión de subtítulos no pertenece a esta ejecución.")
        return latest
    original = CaptionTrack.model_validate_json(_read_artifact(storage, source.captions))
    return SubtitleReview(
        revision=0, execution_version=source.execution_version, caption_track=original
    )


def _validate_edits(original: CaptionTrack, edited: CaptionTrack, alignment: WordAlignment) -> None:
    if (
        original.id != edited.id
        or original.language != edited.language
        or original.alignment_id != edited.alignment_id
        or original.revision != edited.revision
    ):
        raise AudioError("Conserva los identificadores, el idioma y la revisión del subtítulo.")
    if original.alignment_id is not None and original.alignment_id != alignment.id:
        raise AudioError("La pista de subtítulos no corresponde a la alineación de esta ejecución.")
    word_ids = {word.word_id for word in alignment.words}
    cue_ids: set[str] = set()
    previous_end = 0
    for cue in edited.cues:
        if cue.id in cue_ids or not set(cue.word_ids) <= word_ids:
            raise AudioError(
                "Los subtítulos deben tener identificadores únicos y palabras conocidas."
            )
        if not previous_end <= cue.start_us < cue.end_us <= alignment.duration_us:
            raise AudioError("Los tiempos de subtítulos deben estar ordenados y dentro del audio.")
        cue_ids.add(cue.id)
        previous_end = cue.end_us


def write_subtitle_review(
    storage: AudioStorage, source: SubtitleReviewSource, edit: SubtitleReviewEdit
) -> SubtitleReview:
    current = read_subtitle_review(storage, source)
    conflict = "La revisión de subtítulos cambió. Carga la revisión más reciente."
    if (
        edit.execution_version != source.execution_version
        or edit.expected_revision != current.revision
    ):
        raise SubtitleReviewConflict(conflict)
    alignment = WordAlignment.model_validate_json(_read_artifact(storage, source.alignment))
    _validate_edits(current.caption_track, edit.caption_track, alignment)
    if edit.caption_track == current.caption_track:
        return current

    revision = SubtitleReview(
        revision=current.revision + 1,
        execution_version=source.execution_version,
        caption_track=edit.caption_track,
    )
    directory = _directory(storage, source)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / str(revision.revision)
    with TemporaryDirectory(prefix=".subtitle-review-", dir=directory) as scratch:
        # Rename a nonempty directory so a concurrent writer cannot replace an existing revision.
        working = Path(scratch) / "revision"
        working.mkdir()
        payload = revision.model_dump(by_alias=True, exclude_unset=True, mode="json")
        write_audio_document(payload, working / "review.json")
        try:
            working.rename(destination)
        except OSError as error:
            if destination.exists():
                raise SubtitleReviewConflict(conflict) from error
            raise
    return revision
