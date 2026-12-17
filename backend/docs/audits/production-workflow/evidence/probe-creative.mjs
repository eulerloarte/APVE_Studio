import { mkdtempDisposable, readFile, readdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { candidateCatalog, planProduction } from "../../../../workers/creative/src/plan.ts";
import { stageCreativeSkills } from "../../../../workers/creative/src/skills.ts";
import { creativeOutput } from "../../../../workers/creative/src/structured.ts";
import { compilePlan } from "../../../../packages/scene-compiler/src/index.ts";

const capture = JSON.parse(await readFile(new URL("./frontend-http.json", import.meta.url), "utf8"));
const registry = JSON.parse(await readFile(new URL("../../../../src/apve/modules/registry/builtin_resources.json", import.meta.url), "utf8"));
const candidates = (Array.isArray(registry) ? registry : registry.resources)
  .filter((entry) => ["typography.animated-title", "data.bar-chart"].includes(entry.id) && entry.version === "1.0.0");
const controller = new AbortController();
const results = [];
for (const row of capture.matrix.filter(({ mode }) => mode === "ASSISTED" || mode === "AUTOMATIC")) {
  const { brief } = row.calls[0].body;
  const catalog = candidateCatalog(candidates, brief);
  const titleLayer = { componentId: "typography.animated-title", version: "1.0.0", props: { text: "Energía" } };
  const start = { id: "apertura", narrativePurpose: "Presentar el tema", narration: "Presentar energía.", strategy: "composition",
    targetDurationSeconds: 5, layers: [titleLayer] };
  const next = { id: "cierre", narrativePurpose: "Mostrar el resultado", narration: "Cerrar el ejemplo.", strategy: "composition",
    targetDurationSeconds: 15, layers: [titleLayer], transition: { kind: "fade", durationInFrames: 8 } };
  if (row.input === "dataset") {
    next.datasetIds = [brief.datasets[0].id];
    next.layers = [{ componentId: "data.bar-chart", version: "1.0.0", props: {
      dataset: { id: brief.datasets[0].id, labelKey: "mes", valueKey: "energia" },
    } }];
  }
  const fixture = { schemaVersion: "1.0.0", title: "Prueba local", narrative: "Ejemplo sintético", scenes: [start, next] };
  const prompts = [];
  const reservations = [];
  const snapshots = {};
  const receipt = (value) => ({ value, usage: null, model: null, sessionId: null });
  const provider = {
    async generatePlan(prompt) {
      prompts.push({ operation: "plan", prompt });
      return receipt(creativeOutput.plan.decode(creativeOutput.plan.encode(fixture)));
    },
    async repairScene(prompt) {
      prompts.push({ operation: "repair", prompt });
      return receipt(start);
    },
  };
  const budget = {
    run(operation, estimatedTokens, candidateCount, signal, invoke) {
      reservations.push({ operation, estimatedTokens, candidateCount });
      return invoke(signal);
    },
  };
  const work = await mkdtempDisposable(join(tmpdir(), "apve-audit-skills-"));
  try {
    const skillSize = await stageCreativeSkills(work.path, brief, catalog);
    const skills = await readdir(join(work.path, ".agents", "skills"));
    const plan = await planProduction({ brief, catalog, skillSize, signal: controller.signal, budget, provider });
    if (row.input === "dataset") {
      const dsl = compilePlan(plan);
      snapshots.dataClip = dsl.tracks[0].clips.find((clip) => clip.component?.componentId === "data.bar-chart");
    }
    results.push({ mode: row.mode, input: row.input, skills, prompts, reservations, normalizedPlan: plan, ...snapshots });
  } finally {
    await work.remove();
  }
}
console.log(JSON.stringify({
  evidence: "Contexto y outputSchema obtenidos del código ejecutado con proveedor en memoria y catálogo fixture; sin SDK remoto.",
  planOutputSchema: creativeOutput.plan.schema, repairOutputSchema: creativeOutput.repair.schema, results,
}, null, 2));
