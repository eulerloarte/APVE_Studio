"""Publish a versioned manual timing correction using an existing local narration."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.public import AlignmentCorrection, AudioError, correct_alignment


class WordEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    word_id: str = Field(alias="wordId", min_length=1, max_length=128)
    start_us: int | None = Field(alias="startUs", ge=0)
    end_us: int | None = Field(alias="endUs", ge=0)


class Edits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_revision: int = Field(alias="expectedRevision", ge=1)
    edits: list[WordEdit] = Field(min_length=1, max_length=50_000)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage", type=Path, default=Path("var/media"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--edits", type=Path, required=True)
    options = parser.parse_args()
    storage = LocalStorage(options.storage)
    try:
        edit_path: Path = options.edits
        edits = Edits.model_validate_json(edit_path.read_bytes())
        result = correct_alignment(
            storage,
            options.source,
            options.output,
            edits.expected_revision,
            tuple(
                AlignmentCorrection(item.word_id, item.start_us, item.end_us)
                for item in edits.edits
            ),
        )
        assert result.captions is not None
        bundle = {
            "manifest": result.manifest.wire(),
            "alignment": result.alignment.wire(),
            "captions": result.captions.wire(),
        }
        voice = result.manifest.mix or result.manifest.voice
        documents = {
            "narration-bundle.json": bundle,
            "media-map.json": {voice.id: storage.path(voice.uri).as_posix()},
        }
        for name, document in documents.items():
            storage.path(f"{options.output}/{name}").write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        print(
            json.dumps(
                {
                    "revision": result.alignment.revision,
                    "voiceSha256": voice.sha256,
                    "artifacts": [ref.wire() for ref in result.references],
                },
                ensure_ascii=False,
            )
        )
    except (AudioError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
