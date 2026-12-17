"""Package the CP-00 source reference using a narrow allowlist."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[4]
ROOT_FILES = (
    ".dependency-cruiser.cjs", ".env.example", ".gitignore", ".prettierignore",
    ".prettierrc.json", "AGENTS.md", "README.md", "compose.backend.yaml",
    "compose.test.yaml", "compose.yaml", "eslint.config.mjs", "package.json",
    "pnpm-lock.yaml", "pnpm-workspace.yaml", "tsconfig.base.json", "turbo.json",
    "backend/alembic.ini", "backend/package.json", "backend/pyproject.toml", "backend/uv.lock",
    "frontend/next-env.d.ts", "frontend/next.config.mjs", "frontend/package.json",
    "frontend/playwright.config.ts", "frontend/postcss.config.mjs", "frontend/tsconfig.json",
)
SOURCE_DIRS = (
    ".github/workflows", "backend/contracts", "backend/examples", "backend/infrastructure",
    "backend/migrations", "backend/packages", "backend/scripts", "backend/skills", "backend/src",
    "backend/tests", "backend/verification", "backend/workers", "frontend/infrastructure",
    "frontend/public", "frontend/src", "frontend/tests",
)
ALLOWED_SUFFIXES = {
    ".cfg", ".cjs", ".css", ".dockerignore", ".js", ".json", ".md", ".mjs", ".mts",
    ".py", ".tla", ".toml", ".ts", ".tsx", ".yaml", ".yml", ".conf", ".svg",
}
INDEX = "CP-00-SHA256.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_files() -> list[Path]:
    files = [ROOT / name for name in ROOT_FILES]
    for directory in SOURCE_DIRS:
        for folder, subdirs, names in (ROOT / directory).walk():
            subdirs[:] = [
                name for name in subdirs
                if not name.startswith((".", "__"))
                and name not in {"node_modules", "dist", "results", "benchmark"}
            ]
            files.extend(
                folder / name for name in names
                if not name.startswith(".") and (
                    Path(name).suffix in ALLOWED_SUFFIXES or name.endswith(".Dockerfile")
                )
            )
    return sorted(files, key=lambda path: path.relative_to(ROOT).as_posix())


def git(*args: str) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def create(archive_path: Path) -> dict[str, object]:
    head = git("rev-parse", "--verify", "HEAD")
    files = source_files()
    hashes: dict[str, str] = {}
    with ZipFile(archive_path, "x") as archive:
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Archivo de referencia ausente o enlazado: {name}")
            data = path.read_bytes()
            hashes[name] = digest(data)
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=9)
        index = json.dumps(hashes, ensure_ascii=True, sort_keys=True, indent=2).encode() + b"\n"
        archive.writestr(ZipInfo(INDEX), index, compress_type=ZIP_DEFLATED, compresslevel=9)
    return verify(archive_path) | {
        "gitRevision": head,
        "gitWorktree": ("unknown: no Git metadata" if head is None else
                        "dirty" if git("status", "--porcelain") else "clean"),
    }


def verify(archive_path: Path) -> dict[str, object]:
    with ZipFile(archive_path) as archive:
        expected: dict[str, str] = json.loads(archive.read(INDEX))
        if archive.namelist() != [*sorted(expected), INDEX]:
            raise ValueError("Las rutas del ZIP difieren del índice CP-00")
        for name, sha256 in expected.items():
            if digest(archive.read(name)) != sha256:
                raise ValueError(f"SHA-256 distinto en {name}")
    return {"files": len(expected), "sha256": digest(archive_path.read_bytes())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = verify(args.archive) if args.verify else create(args.archive)
    print(json.dumps(result))
