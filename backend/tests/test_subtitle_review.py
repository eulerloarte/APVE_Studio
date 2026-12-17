import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest

from apve.bootstrap.api import create_app
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.production.public import ArtifactView, State

_PRODUCTION = UUID("8d742131-0dd0-439e-af3b-d78c375f7050")
_REVIEW = f"/api/v1/productions/{_PRODUCTION}/subtitle-review"


def _fixture_article(
    storage: LocalStorage, identifier: str, kind: str, document: dict[str, object]
) -> ArtifactView:
    uri = f"jobs/fixture/{kind}.json"
    data = json.dumps(document).encode()
    path = storage.path(uri)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return ArtifactView(
        id=identifier,
        uri=uri,
        sha256=hashlib.sha256(data).hexdigest(),
        byte_size=len(data),
        media_type="application/json",
        kind=kind,
    )


def _fixture_artifacts(storage: LocalStorage) -> tuple[ArtifactView, ArtifactView]:
    alignment = _fixture_article(
        storage,
        "alignment-test",
        "alignment",
        {
            "schemaVersion": "1.0.0",
            "id": "alignment-test",
            "language": "es",
            "audioHash": "0" * 64,
            "durationUs": 800_000,
            "segments": [
                {
                    "schemaVersion": "1.0.0",
                    "id": "intro",
                    "text": "Hola.",
                    "startUs": 100_000,
                    "endUs": 500_000,
                    "wordIds": ["intro-w1"],
                }
            ],
            "words": [
                {
                    "wordId": "intro-w1",
                    "segmentId": "intro",
                    "position": 0,
                    "original": "Hola",
                    "normalized": "hola",
                    "startUs": 100_000,
                    "endUs": 500_000,
                    "status": "aligned",
                    "provenance": "fixture",
                }
            ],
            "diagnostics": [],
        },
    )
    captions = _fixture_article(
        storage,
        "captions-test",
        "captions",
        {
            "schemaVersion": "1.0.0",
            "id": "captions-test",
            "alignmentId": "alignment-test",
            "language": "es",
            "revision": 1,
            "cues": [
                {
                    "id": "c1",
                    "wordIds": ["intro-w1"],
                    "text": "Hola.",
                    "startUs": 100_000,
                    "endUs": 500_000,
                }
            ],
        },
    )
    return captions, alignment


class _Productions:
    def __init__(self, artifacts: tuple[ArtifactView, ArtifactView]) -> None:
        self.artifacts = artifacts
        self.state = State.COMPLETED
        self.execution_version = 2

    async def get(self, identifier: str) -> SimpleNamespace:
        assert identifier == str(_PRODUCTION)
        return SimpleNamespace(state=self.state, execution_version=self.execution_version)

    async def get_artifacts(self, identifier: str, *, current: bool) -> tuple[ArtifactView, ...]:
        assert identifier == str(_PRODUCTION) and current
        return self.artifacts


@pytest.mark.anyio
async def test_subtitle_review_appends_revisions_and_keeps_the_rendered_caption_artifact(
    tmp_path: Path,
) -> None:
    storage = LocalStorage(tmp_path)
    app = create_app()
    productions = _Productions(_fixture_artifacts(storage))
    app.state.services = SimpleNamespace(productions=productions, storage=storage)
    source_path = storage.path(productions.artifacts[0].uri)
    original_bytes = source_path.read_bytes()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        original = await client.get(_REVIEW)
        assert original.status_code == 200, original.text
        assert original.json()["revision"] == 0
        assert original.json()["executionVersion"] == 2

        track = original.json()["captionTrack"]
        track["cues"][0]["text"] = "¡Hola!"
        edit = {"expectedRevision": 0, "executionVersion": 2, "captionTrack": track}
        first = await client.put(_REVIEW, json=edit)
        assert first.status_code == 200, first.text
        assert first.json()["revision"] == 1
        assert (await client.get(_REVIEW)).json() == first.json()
        assert source_path.read_bytes() == original_bytes
        assert (await client.put(_REVIEW, json=edit)).status_code == 409

        edit["expectedRevision"] = 1
        assert (await client.put(_REVIEW, json=edit)).json()["revision"] == 1
        track["cues"][0]["wordIds"] = ["no-existe"]
        invalid_word = await client.put(_REVIEW, json=edit)
        assert invalid_word.status_code == 422 and "palabras conocidas" in invalid_word.text
        track["cues"][0].update({"wordIds": ["intro-w1"], "endUs": 900_000})
        invalid_range = await client.put(_REVIEW, json=edit)
        assert invalid_range.status_code == 422 and "dentro del audio" in invalid_range.text
        assert (await client.get(_REVIEW)).json() == first.json()

        track["cues"][0]["endUs"] = 600_000
        track["alignmentId"] = "alignment-incorrecta"
        assert (await client.put(_REVIEW, json=edit)).status_code == 422
        track["alignmentId"] = "alignment-test"

        track["cues"][0]["endUs"] = 600_000
        track["cues"][0]["text"] = "Hola desde Studio."
        revised = await client.put(_REVIEW, json=edit)
        assert revised.status_code == 200, revised.text
        assert revised.json()["revision"] == 2
        assert storage.path(f"subtitle-reviews/{_PRODUCTION}/2/1/review.json").is_file()

        productions.execution_version = 3
        assert (await client.get(_REVIEW)).json()["revision"] == 0
        assert (await client.put(_REVIEW, json=edit)).status_code == 409
        productions.state = State.RENDERING
        assert (await client.get(_REVIEW)).status_code == 404


@pytest.mark.anyio
async def test_subtitle_review_only_accepts_one_concurrent_writer(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    app = create_app()
    app.state.services = SimpleNamespace(
        productions=_Productions(_fixture_artifacts(storage)), storage=storage
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        original = (await client.get(_REVIEW)).json()

        async def edit(text: str) -> httpx.Response:
            track = original["captionTrack"] | {
                "cues": [original["captionTrack"]["cues"][0] | {"text": text}]
            }
            return await client.put(
                _REVIEW,
                json={"expectedRevision": 0, "executionVersion": 2, "captionTrack": track},
            )

        first, second = await asyncio.gather(edit("Hola uno."), edit("Hola dos."))
        assert {first.status_code, second.status_code} == {200, 409}
        latest = await client.get(_REVIEW)
        assert latest.json() == (first if first.status_code == 200 else second).json()

    reopened = create_app()
    reopened.state.services = app.state.services
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=reopened), base_url="http://127.0.0.1"
    ) as client:
        persisted = await client.get(_REVIEW)
        assert persisted.json() == latest.json()
