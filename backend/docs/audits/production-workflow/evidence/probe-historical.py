"""Read the existing mixed narration Studio regression without rendering."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
MEDIA = ROOT / "var" / "media"
TEST = ROOT / "frontend" / "test-results" / "render-mezcla-escenas"
TEXT = "La voz comienza en la última escena."


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    dsl = next(
        dsl for file in (MEDIA / "jobs").glob("*/*/compiled.json")
        if (dsl := read(file)).get("durationInFrames") == 270
        and any(
            cue["text"] == TEXT
            for track in dsl["tracks"] if track["kind"] == "captions"
            for clip in track["clips"] for cue in clip["captions"]["cues"]
        )
    )
    audio_clip = next(track["clips"][0] for track in dsl["tracks"] if track["kind"] == "audio")
    voice_uri = Path(audio_clip["audio"]["artifact"]["uri"])
    audio = read(MEDIA / voice_uri.with_name("audio.json"))
    alignment = read(MEDIA / voice_uri.with_name("alignment.json"))
    captions = read(MEDIA / voice_uri.with_name("captions.json"))
    video = next(TEST.rglob("studio-final.mp4"))
    video_hash = sha(video)
    matching_stored_copy = any(
        media.stat().st_size == video.stat().st_size and sha(media) == video_hash
        for media in (MEDIA / "jobs").glob("*/*/final.mp4")
    )
    reports = [
        {key: report[key] for key in ("status", "durationInFrames", "findings", "measurements")}
        for file in (MEDIA / "jobs").glob("*/*/quality.json")
        if (report := read(file)).get("durationInFrames") == 270
        and abs(report.get("measurements", {}).get("durationSeconds", 0) - 9.003) < 0.002
    ]
    metrics = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,codec_type,width,height,avg_frame_rate,nb_frames", "-of", "json", video
    ]))
    sound = {}
    for name, start, duration in [("intro", 0, 3), ("sceneWithVoice", 4, 2)]:
        ffmpeg = subprocess.run([
            "ffmpeg", "-hide_banner", "-ss", str(start), "-i", video, "-t", str(duration), "-vn", "-af",
            "astats=metadata=0:reset=0", "-f", "null", "-"
        ], check=True, capture_output=True, text=True)
        line = next(line for line in reversed(ffmpeg.stderr.splitlines()) if "RMS level dB: " in line)
        recorded = line.split("RMS level dB: ")[-1]
        sound[name] = {"startSeconds": start, "lengthSeconds": duration,
            "rmsDbfs": float(recorded) if recorded != "-inf" else "-inf"}
    manifest_excerpt = {key: value for key, value in dsl["renderManifest"].items()
        if key not in {"id", "sourceHash", "registrySnapshotId"}}
    shown_clip = {key: audio_clip[key] for key in ("startFrame", "durationInFrames", "sourceStartFrame", "sourceDurationInFrames")}
    shifted_cue = next(track["clips"][0]["captions"]["cues"][0]
        for track in dsl["tracks"] if track["kind"] == "captions")
    assert matching_stored_copy and shown_clip["startFrame"] == 120
    assert shifted_cue["startUs"] - captions["cues"][0]["startUs"] == 4_000_000
    print(json.dumps({
        "evidence": "Extractos de la prueba sintética histórica de Studio; ids de trabajo y huellas omitidos.",
        "audioManifest": {"schemaVersion": audio["schemaVersion"], "language": audio["language"],
            "method": audio["method"], "durationUs": audio["durationUs"], "sampleRate": audio["sampleRate"],
            "channels": audio["channels"], "provider": audio["voiceProfile"]["provider"],
            "voiceId": audio["voiceProfile"]["id"], "diagnosticCodes": [value["code"] for value in audio["diagnostics"]]},
        "wordAlignment": {"segment": alignment["segments"][0], "firstWord": alignment["words"][0]},
        "captionTrack": {"waveTime": captions["cues"][0], "videoTime": shifted_cue},
        "compiledVideoDsl": {"width": dsl["width"], "height": dsl["height"], "fps": dsl["fps"],
            "durationInFrames": dsl["durationInFrames"], "audioClip": shown_clip,
            "renderManifestExcerpt": manifest_excerpt},
        "qualityReportExcerptsMatchingTimeline": reports,
        "download": {"matchedFinalFileBySHA256": matching_stored_copy, "ffprobe": metrics, "rms": sound},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
