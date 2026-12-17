"""Expose the local, pure Production handoff to the CP-00 harness."""

import json
import sys
from typing import Any

from apve.modules.production.application.creative_handoff import (
    attach_composition,
    definitive_script,
    provider_defaults,
    resolve_narrative,
)
from apve.shared_kernel.contracts import CreativeNarrative, CreativePlan, ProductionBrief
from apve.shared_kernel.narrative import creative_narrative_inputs, materialize_narrative


def dispatch(data: dict[str, Any]) -> object:
    if data["action"] == "ping":
        return True
    brief = ProductionBrief.model_validate(data["brief"])
    match data["action"]:
        case "prepare":
            sequential = data["route"] == "sequential"
            if sequential:
                brief = brief.model_copy(update={"creative_settings": provider_defaults()})
            locked = definitive_script(brief) if sequential else None
            result = {
                "brief": brief.wire(),
                "segments": [part.wire() for part in creative_narrative_inputs(brief)],
                "locked": locked.wire() if locked is not None else None,
            }
        case "narrative":
            result = resolve_narrative(
                brief, CreativeNarrative.model_validate(data["value"])
            ).wire()
        case "monolithic":
            result = materialize_narrative(
                brief,
                CreativePlan.model_validate(data["value"]),
                assisted=True,
            ).wire()
        case "compose":
            result = attach_composition(
                CreativePlan.model_validate(data["locked"]),
                CreativePlan.model_validate(data["value"]),
            ).wire()
        case _:
            raise ValueError("Operación CP-00 desconocida")
    return result


def main() -> None:
    if "--lines" in sys.argv:
        for line in sys.stdin:
            try:
                response = {"ok": True, "value": dispatch(json.loads(line))}
            except (KeyError, ValueError) as error:
                response = {"ok": False, "error": str(error).splitlines()[0]}
            print(json.dumps(response, ensure_ascii=True), flush=True)
    else:
        print(json.dumps(dispatch(json.load(sys.stdin)), ensure_ascii=True))


if __name__ == "__main__":
    main()
