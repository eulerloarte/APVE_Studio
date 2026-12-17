"""Install the pinned APVE audio artifacts into the local model cache."""

import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

from apve.modules.audio.models import (
    ASR_MODEL,
    CTC_MODEL,
    KOKORO_CANDIDATE,
    PIPER_VOICES,
    PUNKT_ARCHIVE,
    PUNKT_URL,
)


def _sha256(path: Path) -> str:
    with path.open("rb") as model:
        return hashlib.file_digest(model, "sha256").hexdigest()


def _download(url: str, path: Path, expected: str) -> None:
    if path.is_file() and _sha256(path) == expected:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w+b", dir=path.parent, prefix=".download-", delete=False
    ) as temporary:
        pending = Path(temporary.name)
    try:
        with urlopen(url, timeout=60) as response, pending.open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        if _sha256(pending) != expected:
            raise ValueError(f"El archivo descargado {path.name} tiene un hash inesperado.")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def _install_punkt(cache: Path) -> None:
    directory = cache / "nltk" / "tokenizers"
    archive = directory / PUNKT_ARCHIVE.filename
    _download(PUNKT_URL, archive, PUNKT_ARCHIVE.sha256)
    spanish = directory / "punkt_tab" / "spanish"
    spanish.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as package:
        for name in (
            "abbrev_types.txt",
            "collocations.tab",
            "ortho_context.tab",
            "sent_starters.txt",
        ):
            (spanish / name).write_bytes(package.read(f"punkt_tab/spanish/{name}"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=Path(os.environ.get("APVE_AUDIO_MODELS_DIR", "var/models"))
    )
    parser.add_argument("--only", choices=("piper", "alignment", "asr", "kokoro"))
    options = parser.parse_args()
    cache: Path = options.cache.resolve()
    try:
        models = (
            (KOKORO_CANDIDATE,)
            if options.only == "kokoro"
            else (*PIPER_VOICES, CTC_MODEL, ASR_MODEL)
        )
        for model in models:
            if options.only not in (None, model.category):
                continue
            for resource in model.files:
                _download(
                    f"{model.origin}/{resource.filename}",
                    model.location(cache) / resource.filename,
                    resource.sha256,
                )
            print(
                f"{model.category}: {model.id} {model.revision} · archivos verificados", flush=True
            )
        if options.only in (None, "alignment"):
            _install_punkt(cache)
    except (OSError, URLError, ValueError) as exc:
        print(f"No se pudo preparar la caché de modelos: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
