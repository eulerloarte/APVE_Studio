"""Local test bridge to APVE's narrative materializer and Creative Router."""

import json
import sys

from apve.modules.registry.public import (
    RoutingPolicy,
    builtin_registry,
    create_template_plan,
    route_cinematic_slot,
)
from apve.shared_kernel.contracts import CreativePlan, ProductionBrief, SceneRequirement
from apve.shared_kernel.narrative import materialize_narrative


def main() -> None:
    request = json.load(sys.stdin)
    snapshot, manifests = builtin_registry()
    if request["operation"] == "inputs":
        brief = ProductionBrief.model_validate(request["brief"])
        locked = materialize_narrative(brief, CreativePlan.model_validate(request["plan"]))
        reference = {"componentId": "template.technology", "version": "2.0.0"}
        template_brief = ProductionBrief.model_validate(
            brief.wire() | {"mode": "TEMPLATE", "template": reference}
        )
        template = create_template_plan(template_brief)
        scene = next(scene for scene in template.scenes if scene.id == "comando")
        print(
            json.dumps(
                {
                    "registry": snapshot.wire(),
                    "catalog": [m.wire() for m in manifests],
                    "locked": locked.wire(),
                    "recipe": {"reference": reference, "scene": scene.wire()},
                }
            )
        )
    elif request["operation"] == "route":
        visible = frozenset((item["id"], item["version"]) for item in request["visible"])
        ranked = {
            row["key"]: [
                {"componentId": identifier, "version": version}
                for identifier, version in route_cinematic_slot(
                    SceneRequirement.model_validate(row["requirement"]),
                    frozenset(row["capabilities"]),
                    manifests,
                    RoutingPolicy(available=visible),
                )
            ]
            for row in request["queries"]
        }
        print(json.dumps(ranked))
    else:
        raise ValueError("Operación de prueba desconocida")


if __name__ == "__main__":
    main()
