param(
    [Parameter(Mandatory)]
    [ValidateSet('audio', 'rendering', 'quality')]
    [string]$Worker
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
$runId = [guid]::NewGuid().ToString('N')
$output = New-Item -ItemType Directory -Path (Join-Path $repo "var/evidence/deployment/$runId")
$run = @('--rm', '--network', 'none', '--init', '--cap-drop', 'ALL', '--security-opt',
    'no-new-privileges', '--mount', "type=bind,source=$($output.FullName),target=/evidence")

switch ($Worker) {
    'audio' {
        $models = (Resolve-Path (Join-Path $repo 'var/models')).Path
        $script = Join-Path $repo 'backend/docs/audits/cp-02/evidence/run_audio_evidence.py'
        $audio = $run + @('--cpus', '3', '--memory', '4g', '-e', 'OMP_NUM_THREADS=2', '-e', 'MKL_NUM_THREADS=2',
            '--mount', "type=bind,source=$models,target=/var/lib/apve/model-source,readonly",
            '--mount', "type=bind,source=$script,target=/fixture.py,readonly", 'apve-audio:local')
        docker run @audio python /fixture.py --output /evidence --models /var/lib/apve/models
        $generated = Get-Content (Join-Path $output.FullName 'generated.json') -Raw | ConvertFrom-Json
        $imported = Get-Content (Join-Path $output.FullName 'imported.json') -Raw | ConvertFrom-Json
        if ($generated.timeline.status -ne 'READY' -or $generated.timeline.durationUs -le 0 -or
            $imported.timeline.status -ne 'BLOCKED_DURATION') {
            throw 'La síntesis, alineación o validación de duración no produjo la evidencia esperada.'
        }
    }
    'rendering' {
        $plan = Join-Path $repo 'backend/examples/3d-data-storytelling.json'
        $render = $run + @('--cpus', '4', '--memory', '5g', '--shm-size', '512m', '--mount',
            "type=bind,source=$plan,target=/plan.json,readonly", 'apve-rendering:local')
        docker run @render node --import tsx src/cli.ts compile /plan.json /evidence/compiled.json
        $dsl = Get-Content (Join-Path $output.FullName 'compiled.json') -Raw | ConvertFrom-Json
        $resources = $dsl.tracks | ForEach-Object { $_.clips } | ForEach-Object { $_.component.componentId }
        if ('environment.procedural-city' -notin $resources -or 'typography.animated-title' -notin $resources) {
            throw 'El DSL debe conservar la ciudad 3D y la capa tipográfica.'
        }
        $clip = @('--browser', '/usr/bin/chromium-headless-shell', '--range', '11:26', '--scale', '0.4',
            '--concurrency', '1', '--cache', '/evidence/cache')
        docker run @render node --import tsx src/cli.ts render /evidence/compiled.json /evidence/sample.mp4 @clip
        $probe = docker run @render ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height,nb_frames -of json /evidence/sample.mp4
        $probe | Set-Content (Join-Path $output.FullName 'ffprobe.json')
        $video = ($probe | ConvertFrom-Json).streams[0]
        if ($video.codec_name -ne 'h264' -or [int]$video.nb_frames -ne 16) { throw 'El clip compilado no coincide.' }
        docker run @render ffmpeg -nostdin -v error -ss 0.25 -i /evidence/sample.mp4 -frames:v 1 /evidence/sample.png
    }
    'quality' {
        $example = Join-Path $repo 'backend/examples/results/narrated-word-anchor'
        $quality = $run + @('--cpus', '1', '--memory', '1g', '--mount',
            "type=bind,source=$example.mp4,target=/source.mp4,readonly", '--mount',
            "type=bind,source=$example.dsl.json,target=/source.json,readonly", 'apve-quality:local')
        $silent = @('-f', 'lavfi', '-i', 'anullsrc=sample_rate=48000:channel_layout=stereo',
            '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-shortest')
        docker run @quality ffmpeg -nostdin -v error -i /source.mp4 @silent /evidence/silent.mp4
        @'
import asyncio
from pathlib import Path

from apve.modules.quality.public import validate_video
from apve.shared_kernel.contracts import CompiledVideoDSL


async def main():
    dsl = CompiledVideoDSL.model_validate_json(Path("/source.json").read_bytes())
    accepted = await validate_video(Path("/source.mp4"), "narrated-fixture", dsl, final=True)
    rejected = await validate_video(Path("/evidence/silent.mp4"), "silent-fixture", dsl, final=True)
    Path("/evidence/passed.json").write_text(accepted.model_dump_json(by_alias=True, indent=2))
    Path("/evidence/failed.json").write_text(rejected.model_dump_json(by_alias=True, indent=2))
    assert accepted.status == "passed", accepted.findings
    assert rejected.status == "failed", rejected.findings
    assert any(finding.code == "AUDIO_SILENCE" for finding in rejected.findings)
    print("Valid narration passed and encoded silence failed with AUDIO_SILENCE.")


asyncio.run(main())
'@ | docker run -i @quality python -
    }
}

Write-Output "Evidencia $Worker en $($output.FullName)"
