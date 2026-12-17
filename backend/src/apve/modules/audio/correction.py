from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from apve.shared_kernel.contracts import (
    ArtifactReference,
    AudioManifest,
    CaptionTrack,
    WordAlignment,
)

from .application import (
    AudioArtifacts,
    artifact_identifier,
    artifact_reference,
    build_caption_track,
    diagnostic,
    write_audio_document,
)
from .domain import AudioError, normalize_spanish
from .ports import AudioStorage


@dataclass(frozen=True, slots=True)
class AlignmentCorrection:
    word_id: str
    start_us: int | None
    end_us: int | None


def _verified(storage: AudioStorage, reference: ArtifactReference) -> Path:
    if reference.byte_size is None:
        raise AudioError("La referencia del artefacto carece de un tamaño verificable.")
    return storage.verify(reference.uri, reference.sha256, reference.byte_size)


def correct_alignment(
    storage: AudioStorage,
    source_manifest_uri: str,
    work: str,
    expected_revision: int,
    edits: tuple[AlignmentCorrection, ...],
) -> AudioArtifacts:
    source_manifest = storage.path(source_manifest_uri)
    manifest = AudioManifest.model_validate_json(source_manifest.read_bytes())
    if manifest.captions is None:
        raise AudioError("La revisión de subtítulos requiere una pista de subtítulos habilitada.")
    original = WordAlignment.model_validate_json(
        _verified(storage, manifest.alignment).read_bytes()
    )
    source_captions = CaptionTrack.model_validate_json(
        _verified(storage, manifest.captions).read_bytes()
    )
    _verified(storage, manifest.voice)
    if manifest.mix is not None:
        _verified(storage, manifest.mix)
    if (
        manifest.alignment.id != original.id
        or manifest.captions.id != source_captions.id
        or (
            source_captions.alignment_id is not None and source_captions.alignment_id != original.id
        )
        or manifest.voice.sha256 != original.audio_hash
        or manifest.duration_us != original.duration_us
    ):
        raise AudioError("La revisión de audio contiene referencias incompatibles.")
    previous_revision = original.revision or 1
    if expected_revision != previous_revision:
        raise AudioError("La revisión de alineación cambió. Carga la más reciente.")
    requested = {edit.word_id: edit for edit in edits}
    if not 1 <= len(edits) <= 50_000 or len(requested) != len(edits):
        raise AudioError("Indica palabras diferentes para la corrección.")
    prior_words = list(original.words)
    if [word.position for word in prior_words] != list(range(len(prior_words))):
        raise AudioError("El orden original de la alineación es inválido.")
    if not requested.keys() <= {word.word_id for word in prior_words}:
        raise AudioError("La corrección incluye un identificador de palabra desconocido.")
    by_segment: dict[str, list[tuple[str, int | None, int | None]]] = {}
    updated_words: list[dict[str, object]] = []
    prior_start, prior_end = 0, 0
    for word in prior_words:
        edit = requested.get(word.word_id)
        start = word.start_us if edit is None else edit.start_us
        end = word.end_us if edit is None else edit.end_us
        if (start is None) != (end is None):
            raise AudioError("Indica ambos límites de palabra, o deja ambos en nulo.")
        if start is not None and end is not None:
            if not (prior_start <= start < end <= manifest.duration_us and prior_end <= end):
                raise AudioError(
                    f"Los límites de {word.word_id} salen del audio o alteran el orden."
                )
            prior_start, prior_end = start, end
        values = word.wire()
        if edit is not None:
            values.pop("confidence", None)
            values.pop("phonemes", None)
            values.update(
                {
                    "startUs": start,
                    "endUs": end,
                    "status": "unaligned" if start is None else "aligned",
                    "provenance": "apve:operator:annotation",
                }
            )
        updated_words.append(values)
        by_segment.setdefault(word.segment_id, []).append((word.word_id, start, end))

    segments: list[dict[str, object]] = []
    for segment in original.segments:
        values = segment.wire()
        measured = by_segment.pop(segment.id, [])
        starts = [start for _, start, _ in measured if start is not None]
        ends = [end for _, _, end in measured if end is not None]
        values.update(
            {
                "wordIds": [word_id for word_id, _, _ in measured],
                "startUs": starts[0] if starts else None,
                "endUs": ends[-1] if ends else None,
            }
        )
        segments.append(values)
    if by_segment:
        raise AudioError("La alineación original contiene palabras sin segmento.")

    asr_transcript = (manifest.parameters or {}).get("asrTranscript")
    text = manifest.original_script or (asr_transcript if isinstance(asr_transcript, str) else None)
    normalized = normalize_spanish(text or " ".join(word.original for word in prior_words))
    if len(normalized.words) != len(prior_words):
        raise AudioError("El guion original no conserva las mismas posiciones de palabra.")
    notes = [item.wire() for item in original.diagnostics if item.code != "audio.words.unaligned"]
    notes.append(
        diagnostic(
            "audio.alignment.corrected", f"Palabras corregidas: {len(edits)}.", "info"
        ).wire()
    )
    coverage = sum(word["status"] == "aligned" for word in updated_words) / len(updated_words)
    if coverage < 1:
        notes.append(
            diagnostic("audio.words.unaligned", f"Cobertura alineada: {coverage:.1%}.").wire()
        )

    revision = previous_revision + 1
    alignment_uri, captions_uri, manifest_uri = (
        f"{work}/{name}" for name in ("alignment.json", "captions.json", "audio.json")
    )
    destination = storage.path(manifest_uri).parent
    if destination.exists():
        raise AudioError(
            "El destino de la corrección ya existe. Usa un directorio de revisión nuevo."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    alignment_id = artifact_identifier(alignment_uri, "alignment")
    alignment = WordAlignment.model_validate(
        original.wire()
        | {
            "id": alignment_id,
            "revision": revision,
            "words": updated_words,
            "segments": segments,
            "diagnostics": notes,
        }
    )
    captions_id = artifact_identifier(captions_uri, "captions")
    generated = build_caption_track(alignment, normalized, captions_id)
    caption_values = generated.wire() | {"revision": revision}
    if source_captions.style is not None:
        caption_values["style"] = source_captions.style
    captions = CaptionTrack.model_validate(caption_values)
    with TemporaryDirectory(prefix=".audio-revision-", dir=destination.parent) as scratch:
        working = Path(scratch)
        write_audio_document(alignment.wire(), working / "alignment.json")
        write_audio_document(captions.wire(), working / "captions.json")
        alignment_ref = artifact_reference(
            working / "alignment.json", alignment_uri, alignment_id, "application/json"
        )
        captions_ref = artifact_reference(
            working / "captions.json", captions_uri, captions_id, "application/json"
        )
        manifest_id = artifact_identifier(manifest_uri, "audio-manifest")
        parameters: dict[str, object] = dict(manifest.parameters or {})
        parameters.pop("medianReportedConfidence", None)
        parameters.update(
            {
                "coverage": coverage,
                "correctedWords": len(edits),
                "supersedesManifestId": manifest.id,
                "supersedesAlignmentId": original.id,
                "alignmentRevision": revision,
            }
        )
        corrected = AudioManifest.model_validate(
            manifest.wire()
            | {
                "id": manifest_id,
                "method": "manual",
                "alignment": alignment_ref.wire(),
                "captions": captions_ref.wire(),
                "diagnostics": notes,
                "parameters": parameters,
            }
        )
        write_audio_document(corrected.wire(), working / "audio.json")
        manifest_ref = artifact_reference(
            working / "audio.json", manifest_uri, manifest_id, "application/json"
        )
        working.rename(destination)
    return AudioArtifacts(
        corrected, alignment, captions, (alignment_ref, captions_ref, manifest_ref)
    )
