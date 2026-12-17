"""Run the pinned TLC model checker and optionally retain its report."""

import argparse
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

TOOL_URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar"
TOOL_SHA256 = "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
MODEL = Path(__file__).resolve().parent


def verify_binary(jar: Path) -> None:
    with jar.open("rb") as file:
        actual = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != TOOL_SHA256:
        raise ValueError("The local TLC binary does not match the pinned official release")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, help="Previously downloaded official tla2tools.jar")
    parser.add_argument(
        "--report", type=Path, help="Write the verbatim TLC output to this text file"
    )
    options = parser.parse_args()
    java = shutil.which("java")
    if java is None:
        parser.error("A Java runtime is required")
    with tempfile.TemporaryDirectory(prefix="apve-tlc-") as temporary:
        work = Path(temporary)
        jar = options.jar.resolve() if options.jar else work / "tla2tools.jar"
        if not options.jar:
            with urlopen(TOOL_URL, timeout=30) as response, jar.open("xb") as target:
                shutil.copyfileobj(response, target, length=64 * 1024)
        verify_binary(jar)
        result = subprocess.run(
            [
                java,
                "-XX:+UseParallelGC",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                "2",
                "-cleanup",
                "-metadir",
                str(work / "states"),
                "-config",
                "APVEWorkflow.cfg",
                "APVEWorkflow",
            ],
            cwd=MODEL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        print(result.stdout, end="")
        if options.report:
            options.report.parent.mkdir(parents=True, exist_ok=True)
            options.report.write_text(result.stdout, encoding="utf-8")
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
