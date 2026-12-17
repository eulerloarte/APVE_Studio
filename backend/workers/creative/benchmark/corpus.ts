import { parseContract, type CreativeScene, type NarrativeSegment, type ProductionBrief } from "@apve/contracts";

type Scene = {
  id: string;
  purpose: string;
  narration?: string;
  silent?: boolean;
  layer: Pick<CreativeScene["layers"][number], "componentId" | "props">;
};
export type Fixture = {
  id: string;
  source: string;
  topic: string;
  objective: string;
  script?: string;
  unit?: string;
  rows?: { label: string; value: number }[];
  repair?: boolean;
  scenes: Scene[];
};

export function briefFor(fixture: Fixture, budget: NonNullable<ProductionBrief["budget"]>) {
  return parseContract("production-brief", {
    schemaVersion: "1.0.0", mode: "ASSISTED", executionPolicy: "REVIEW_REQUIRED", budget,
    topic: fixture.topic, objective: fixture.objective, audience: "Público general", language: "es-PE",
    targetDurationSeconds: 24, audioMode: "none", constraints: ["Usa solo los datos del fixture."],
    ...(fixture.script ? { script: fixture.script } : { creativePrompt: fixture.objective }),
    ...(fixture.rows ? { datasets: [{
      schemaVersion: "1.0.0", id: "fixture-data", title: fixture.topic,
      source: { name: "Datos sintéticos CP-00 · " + fixture.id }, rows: fixture.rows,
      columns: [
        { key: "label", kind: "category", label: "Etiqueta" },
        { key: "value", kind: "number", label: "Valor", unit: fixture.unit },
      ],
    }] } : {}),
  });
}

export function scenesFor(fixture: Fixture, brief: ProductionBrief, segments: NarrativeSegment[]): CreativeScene[] {
  const scriptIds = segments.filter(({ sourceId }) => sourceId === "script").map(({ id }) => id);
  if (fixture.script && scriptIds.length !== fixture.scenes.length) throw new Error("Cambió la partición del guion literal");
  return fixture.scenes.map((source, index) => ({
    id: source.id, narrativePurpose: source.purpose,
    targetDurationSeconds: brief.targetDurationSeconds / fixture.scenes.length, strategy: "composition",
    layers: [{ ...source.layer, version: "1.0.0" }],
    ...(source.narration ? { narration: source.narration } : {}),
    datasetIds: source.layer.props.dataset ? ["fixture-data"] : [],
    intent: { ...(source.silent ? { silent: true } : {}),
      ...(fixture.script ? { sourceSegmentIds: [scriptIds[index]!] } : {}) },
  }));
}
