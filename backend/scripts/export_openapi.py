"""Export the public HTTP contract without starting the service or opening connections."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from apve.bootstrap.api import app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / "contracts" / "openapi.json"
    document = app.openapi()
    document["paths"] = {
        key: value for key, value in document["paths"].items() if not key.startswith("/internal/")
    }
    output = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if options.check:
        if not path.exists() or path.read_text(encoding="utf-8") != output:
            raise SystemExit("OpenAPI has changed. Run pnpm openapi:generate.")
    else:
        path.write_text(output, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
