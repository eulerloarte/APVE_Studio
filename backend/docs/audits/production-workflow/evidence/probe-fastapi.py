"""Use the application routes and template planner with an in-memory store."""

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from apve.bootstrap.api import create_app
from apve.modules.production.application.dto import ProductionCreate, ProductionView
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import ProductionBrief

HERE = Path(__file__).resolve().parent
STAMP = "2026-12-06T00:00:00Z"


class CaptureStore:
    def __init__(self) -> None:
        self.document = None

    async def create(self, request: ProductionCreate) -> ProductionView:
        self.document = request.brief.wire()
        return ProductionView.model_validate(
            {
                "id": "10000000-0000-4000-8000-000000000002",
                "project_id": request.project_id,
                "state": "CREATED",
                "version": 1,
                "plan_version": 0,
                "execution_version": 1,
                "workflow_type": "GENERATOR",
                "workflow_version": "1.0.0",
                "snapshot_id": None,
                "brief": self.document,
                "created_at": STAMP,
                "updated_at": STAMP,
            }
        )


def inspect_template(brief: dict, template: dict | None = None) -> dict:
    candidate = {**brief, **({"template": template} if template is not None else {})}
    try:
        plan = create_template_plan(ProductionBrief.model_validate(candidate)).wire()
    except ValueError as error:
        return {"error": str(error)}
    return {
        "title": plan["title"],
        "narrative": plan["narrative"],
        "datasetIds": [value["id"] for value in plan.get("datasets", [])],
        "scenes": [
            {
                "purpose": scene["narrativePurpose"],
                "seconds": scene["targetDurationSeconds"],
                "narration": scene.get("narration"),
                "layers": [layer["componentId"] for layer in scene["layers"]],
                "transition": scene.get("transition"),
            }
            for scene in plan["scenes"]
        ],
    }


def main() -> None:
    captured = json.loads((HERE / "frontend-http.json").read_text(encoding="utf-8-sig"))
    app = create_app()
    store = CaptureStore()
    app.state.services = SimpleNamespace(productions=store)
    # Avoid starting FastAPI's lifespan, so this app has no database or broker.
    client = TestClient(app)
    outputs = []
    template_outputs = {}
    for row in [*captured["matrix"], *captured["edgeCases"]]:
        request_body = next(
            (
                call["body"]
                for call in row["calls"]
                if call["path"] == "/api/v1/productions"
            ),
            None,
        )
        if request_body is None:
            continue
        response = client.post("/api/v1/productions", json=request_body)
        assert response.status_code == 201, response.json()
        outputs.append(
            {
                "case": {key: value for key, value in row.items() if key != "calls"},
                "status": response.status_code,
                "validatedBrief": store.document,
            }
        )
        if row["mode"] == "TEMPLATE" and request_body["brief"]["mode"] == "TEMPLATE":
            key = f"{row['input']}-{row['audio']}"
            template_outputs[key] = inspect_template(request_body["brief"])

    data_request = next(row["validatedBrief"] for row in outputs if row["case"] == {"mode": "TEMPLATE", "input": "dataset", "audio": "none"})
    template_outputs["data-template-1.0-with-table"] = inspect_template(
        data_request, {"componentId": "template.data-story", "version": "1.0.0"}
    )
    template_outputs["data-template-2.0-with-table"] = inspect_template(
        data_request, {"componentId": "template.data-story", "version": "2.0.0"}
    )
    template_outputs["data-template-1.0-without-table"] = inspect_template(
        {key: value for key, value in data_request.items() if key != "datasets"},
        {"componentId": "template.data-story", "version": "1.0.0"},
    )
    base = captured["matrix"][0]["calls"][0]["body"]
    failures = {}
    for field, value in {"audience": "A" * 161, "inputKind": "prompt", "targetDurationSeconds": 0}.items():
        response = client.post("/api/v1/productions", json={**base, "brief": {**base["brief"], field: value}})
        assert response.status_code == 422
        failures[field] = {
            "status": response.status_code,
            "errors": [{key: item[key] for key in ("loc", "type", "msg")} for item in response.json()["detail"]],
        }
    print(json.dumps(
        {
            "evidence": "Rutas y validadores FastAPI reales, almacenamiento sustituido. El planificador de plantillas se ejecutó localmente.",
            "create": outputs,
            "rejected": failures,
            "templatePlans": template_outputs,
        },
        ensure_ascii=False, indent=2,
    ))


if __name__ == "__main__":
    main()
