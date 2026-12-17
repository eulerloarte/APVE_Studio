"""Local operator entry point for creative knowledge extraction and review."""

import argparse
import asyncio
import json
import os
from typing import cast
from uuid import UUID

from apve.bootstrap.config import workspace_path
from apve.infrastructure.database.connection import runtime_engine, verify_runtime
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.production.public import Conflict, Missing, ProductionStore
from apve.modules.registry.public import (
    KnowledgeStore,
    RegistryError,
    create_template_plan,
    extract_patterns,
)
from apve.shared_kernel.contracts import KnowledgeStatus


async def execute(args: argparse.Namespace) -> None:
    engine = runtime_engine(os.environ["DATABASE_URL"])
    try:
        await verify_runtime(engine)
        registry = KnowledgeStore(engine)
        project_id = str(UUID(args.project))
        if args.command == "extract":
            storage = LocalStorage(workspace_path(os.environ.get("APVE_STORAGE_DIR", "var/media")))
            production = ProductionStore(engine, storage, create_template_plan)
            source, assembly, snapshot = await production.knowledge_source(
                project_id, str(UUID(args.production))
            )
            resources = await registry.snapshot_resources(snapshot.resources)
            candidates = extract_patterns(project_id, source, assembly, resources, args.license)
            entries = await registry.add_candidates(candidates)
            print(json.dumps([entry.wire() for entry in entries], ensure_ascii=True, indent=2))
        else:
            actor = os.getlogin()
            result = await registry.review(
                project_id,
                str(UUID(args.pattern)),
                args.version,
                cast(KnowledgeStatus, args.status),
                actor=actor,
                reason=args.reason,
            )
            print(json.dumps(result.wire(), ensure_ascii=True, indent=2))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract")
    extract.add_argument("--production", required=True)
    extract.add_argument("--license", required=True)
    review = commands.add_parser("review")
    review.add_argument("--pattern", required=True)
    review.add_argument("--version", type=int, required=True)
    review.add_argument(
        "--status",
        required=True,
        choices=("VALIDATED", "APPROVED", "REJECTED", "DEPRECATED", "REVOKED"),
    )
    review.add_argument("--reason", required=True)
    try:
        asyncio.run(execute(parser.parse_args()))
    except (Conflict, Missing, RegistryError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
