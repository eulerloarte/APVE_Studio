import hashlib
import re
from pathlib import Path

_RELATIVE_URI = re.compile(
    r"[A-Za-z0-9_-]+(?:[.][A-Za-z0-9_-]+)*(?:/[A-Za-z0-9_-]+(?:[.][A-Za-z0-9_-]+)*)+"
)


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, uri: str) -> Path:
        if not _RELATIVE_URI.fullmatch(uri):
            raise ValueError("Invalid artifact URI")
        resolved = (self.root / uri).resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError("Artifact path escapes APVE storage")
        return resolved

    def verify(self, uri: str, expected_sha: str, expected_size: int) -> Path:
        path = self.path(uri)
        if not path.is_file() or path.stat().st_size != expected_size:
            raise ValueError("Artifact path or size does not match the reported value")
        with path.open("rb") as source:
            sha256 = hashlib.file_digest(source, "sha256").hexdigest()
        if expected_sha != sha256:
            raise ValueError("Artifact hash does not match the reported value")
        return path
