import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from apve.infrastructure.database.connection import runtime_engine, verify_runtime
from apve.modules.registry.public import (
    ApprovalEvidence,
    RegistryError,
    RegistryStore,
    review_catalog,
)
from apve.shared_kernel.contracts import QualityReport, ResourceManifest


def prepare(arguments: argparse.Namespace) -> tuple[ResourceManifest, ApprovalEvidence]:
    known = next(
        (
            item
            for item in review_catalog()
            if item.id == arguments.component and item.version == arguments.version
        ),
        None,
    )
    if known is None:
        raise RegistryError("La versión indicada no forma parte del registro ejecutable")
    source = Path(arguments.quality_report).resolve(strict=True)
    if not source.is_file() or source.stat().st_size > 256_000:
        raise RegistryError("El reporte debe ser un archivo JSON local de hasta 256 KB")
    content = source.read_bytes()
    evidence = ApprovalEvidence(
        reviewer=arguments.reviewer,
        license_ref=arguments.license_ref,
        report_sha256=hashlib.sha256(content).hexdigest(),
        report=QualityReport.model_validate_json(content),
    )
    evidence.validate(known)
    return known, evidence


async def approve(identifier: str, known: ResourceManifest, evidence: ApprovalEvidence) -> None:
    engine = runtime_engine(os.environ["DATABASE_URL"])
    try:
        await verify_runtime(engine)
        updated = await RegistryStore(engine).approve_asset_request(identifier, known, evidence)
    finally:
        await engine.dispose()
    print(json.dumps(updated.wire(), ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aprueba un recurso preparado y conserva la evidencia"
    )
    parser.add_argument("request_id")
    parser.add_argument("component")
    parser.add_argument("version")
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--license-ref", required=True)
    parser.add_argument("--quality-report", required=True, type=Path)
    arguments = parser.parse_args()
    try:
        known, evidence = prepare(arguments)
        asyncio.run(
            approve(arguments.request_id, known, evidence), loop_factory=asyncio.SelectorEventLoop
        )
    except KeyError:
        parser.exit(2, "Configura DATABASE_URL para el entorno APVE autorizado.\n")
    except (ValueError, OSError) as error:
        parser.exit(2, f"Aprobación rechazada: {error}\n")
    except SQLAlchemyError:
        parser.exit(3, "No se pudo completar la aprobación en PostgreSQL.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
