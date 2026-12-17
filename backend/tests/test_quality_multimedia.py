import asyncio
import shutil
from pathlib import Path

import pytest

from apve.modules.quality.public import validate_video
from apve.shared_kernel.contracts import CompiledVideoDSL


def test_narrated_video_rejects_an_encoded_but_silent_track(tmp_path: Path) -> None:
    if any(shutil.which(tool) is None for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg and FFprobe are required for the decoded-media regression")
    example = Path(__file__).resolve().parents[1] / "examples" / "results" / "narrated-word-anchor"
    source = example.with_suffix(".mp4")
    dsl = CompiledVideoDSL.model_validate_json(example.with_suffix(".dsl.json").read_bytes())
    silent = tmp_path / "silent.mp4"

    async def evaluate() -> None:
        accepted = await validate_video(source, "narrated-reference", dsl, final=True)
        assert accepted.status == "passed"
        process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=sample_rate=48000:channel_layout=stereo",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(silent),
        )
        assert await asyncio.wait_for(process.wait(), timeout=20) == 0
        rejected = await validate_video(silent, "silent-regression", dsl, final=True)
        assert rejected.status == "failed"
        assert any(finding.code == "AUDIO_SILENCE" for finding in rejected.findings)

    asyncio.run(evaluate())
