import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  parseContract, type CinematicLayer, type CinematicPlan, type CinematicShot, type CinematicSlot, type CreativePlan,
  type CreativeScene, type GlobalVisualDirection, type RegistrySnapshot, type ResourceManifest,
} from "@apve/contracts";
import type { CinematicProvider, MeasuredNarration } from "../src/cinematic-composition.js";
import type { CinematicRouter, SceneRecipe } from "../src/cinematic-routing.js";
import { cinematicOutput } from "../src/structured.js";
import { simulatedCinematicBudget } from "./controlled-context.js";

const python = fileURLToPath(new URL(process.platform === "win32" ? "../../../.venv/Scripts/python.exe" : "../../../.venv/bin/python", import.meta.url));
const bridgeCache = new Map<string, unknown>();
function registryBridge(input: object) {
  const serialized = JSON.stringify(input);
  if (!bridgeCache.has(serialized)) bridgeCache.set(serialized, JSON.parse(execFileSync(python,
    ["-B", "-X", "utf8", fileURLToPath(new URL("./cinematic_registry_bridge.py", import.meta.url))], {
      input: serialized, encoding: "utf8", timeout: 15000, stdio: ["pipe", "pipe", "pipe"],
    })) as unknown);
  return structuredClone(bridgeCache.get(serialized));
}

export const format = { width: 1080, height: 1920, fps: 30, safeInset: 0.12 };
export function builtinRouter(catalog: readonly ResourceManifest[]): CinematicRouter {
  return async (queries) => registryBridge({ operation: "route", queries,
    visible: catalog.map(({ id, version }) => ({ id, version })) }) as Awaited<ReturnType<CinematicRouter>>;
}
const constraints = ["Identificar los valores como datos sintéticos."];
const table = parseContract("dataset", {
  schemaVersion: "1.0.0", id: "serie", title: "Adopción de la herramienta",
  source: { name: "CP-03 · fixture sintético" },
  columns: [{ key: "tool", label: "Herramienta", kind: "category" }, { key: "total", label: "Total", kind: "number", unit: "equipos" }],
  rows: [{ tool: "Inicio", total: 6 }, { tool: "Actual", total: 12 }],
});

export const brief = parseContract("production-brief", {
  schemaVersion: "1.0.0", mode: "ASSISTED", topic: "Del prototipo a la adopción", objective: "Ilustrar una evolución tecnológica ficticia",
  audience: "Equipos de producto", language: "es-PE", targetDurationSeconds: 8, audioMode: "none", constraints,
  datasets: [table], narrativeDescription: "La fundadora muestra el prototipo y compara cifras sintéticas de adopción.",
});

const story: CreativePlan = { schemaVersion: "1.0.0", title: brief.topic, narrative: brief.objective, datasets: [table],
  scenes: [
    ["exchange", "Compartir un prototipo en la oficina"], ["code", "Explicar una comprobación del terminal"],
    ["diagram", "Mostrar las dependencias del flujo"], ["results", "Comparar la adopción ficticia por periodo"],
  ].map(([id, title]) => ({ id: id!, narrativePurpose: title!, strategy: "composition", targetDurationSeconds: 2,
    datasetIds: id === "results" ? [table.id] : [], layers: [] })),
};

export function work(stage: "T06" = "T06") {
  return parseContract("creative-work-unit", {
    schemaVersion: "1.0.0", id: "cp03-work", revision: 1, productionId: "cp03-fixture", productionVersion: 1,
    executionVersion: 1, targetPlanVersion: 1, stage, key: "production", state: "RUNNING", attempt: 1,
    dependencyHash: "a".repeat(64), inputs: [], outputs: [], provider: "CODEX_SDK", skills: [],
    budget: { maxCalls: 10, maxRepairs: 1, targetTokens: 50000, maxCandidates: 12, maxContextTokens: 16000,
      maxSeconds: 60, maxConcurrency: 1, allowAssetExtension: false }, validations: [], errors: [], provenance: "SIMULATED",
  });
}

function layers(entries: [CinematicSlot, CinematicLayer][]) {
  return { slots: entries.map(([slot]) => slot), layers: entries.map(([,layer]) => layer) };
}

function layer(id: string, capability: string, componentId: string, props: CinematicLayer["props"], x = 0.5, y = 0.5,
  entityId?: string, action?: string): [CinematicSlot, CinematicLayer] {
  const initial = { x, y, scale: entityId ? 0.64 : 0.88, opacity: 1 };
  const capabilities = capability === "vector" ? ["character", "vector"] : capability === "office" ? ["world", "office"]
    : capability === "bar-chart" ? ["chart", "bar-chart"] : [capability];
  return [{ id, capabilities, purpose: `Representar ${id}`, actions: action ? [action] : [],
    ...(entityId ? { entityId } : {}), ...(capability === "title" ? { textRationale: "Identifica el hito y deja visible la demostración" } : {}) },
  { slotId: id, resource: { componentId, version: "1.0.0" }, props, initial, final: { ...initial } }];
}

export function cinematicFixture(sourceBrief = brief, sourcePlan = story) {
  const loaded = registryBridge({ operation: "inputs", brief: sourceBrief, plan: sourcePlan }) as {
    registry: RegistrySnapshot; catalog: ResourceManifest[]; locked: CreativePlan;
    recipe: { reference: SceneRecipe["template"]; scene: CreativeScene };
  };
  const { locked, catalog } = loaded;
  const router = builtinRouter(catalog);
  const narrative = locked.narrativeLayout!;
  const direction: GlobalVisualDirection = {
    id: "direction-demo", format, style: "Documental tecnológico", rhythm: "Demostración gradual con cortes por acción",
    constraints, beats: narrative.storyBeats.map((beat) => ({ beatId: beat.id, visualEvent: beat.narrativePurpose,
      claimIds: beat.datasetIds.length ? ["claim-adoption"] : [] })),
    entities: [{ id: "founder", kind: "character", label: "Ada" }, { id: "guest", kind: "character", label: "Noé" }],
    scenes: [],
  };
  const slotsAndLayers = [layers([
    layer("office", "office", "environment.office", { lighting: "day", seed: 107 }),
    layer("ada", "vector", "character.vector", { name: "Ada", action: "Idle" }, 0.34, 0.46, "founder", "Point"),
    layer("noe", "vector", "character.vector", { name: "Noé", action: "Idle" }, 0.68, 0.46, "guest"),
  ]), layers(loaded.recipe.scene.layers.map((selection) => {
    const manifest = catalog.find(({ id, version }) => id === selection.componentId && version === selection.version)!;
    const ability = selection.componentId.startsWith("typography") ? "title" : manifest.capabilities[0]!;
    return layer(selection.id ?? selection.componentId, ability, selection.componentId, selection.props);
  })), layers([
    layer("flow", "flow-diagram", "interface.flow-diagram", { title: "Dependencias", items: [
      { label: "Brief", detail: "Define la intención" }, { label: "Router", detail: "Reúne recursos aprobados" },
      { label: "Render", detail: "Evalúa cada fotograma" },
    ] }),
  ]), layers([
    layer("adoption", "bar-chart", "data.bar-chart", { title: "Adopción sintética", dataset: { id: table.id, labelKey: "tool", valueKey: "total" } }),
  ])];
  const typologies = ["comparativa-negocios", "tecnico-consola", "tecnico-consola", "analisis-y-guia"] as const;
  const proposals: CinematicShot[] = [];
  for (const [index, scene] of locked.scenes.entries()) {
    const choice = slotsAndLayers[index]!;
    const trace = scene.narrativeTrace!;
    const parent = { sceneId: scene.id, directionId: direction.id, beatIds: trace.storyBeatIds };
    const shots = Array.from({ length: index === 0 ? 4 : 1 }, (_, number) => {
      const id = `${scene.id}-${number + 1}`;
      const shot = { id, ...parent, layers: structuredClone(choice.layers), actions: [] } as CinematicShot;
      if (index === 0) {
        shot.camera = { preset: number % 2 ? "camera.orbit" : "camera.dolly-forward" };
        shot.actions.push({ id: `${id}:point`, slotId: "ada", withSlotId: "noe", beatId: parent.beatIds[0]!,
          event: "action", action: "Point", at: { kind: "relative", relation: "ON_START", progress: 0.45 } });
      }
      if (index === 2) {
        shot.layers[0]!.initial.x = 0.39;
        shot.layers[0]!.easing = "ease-out";
        shot.transition = { kind: "fade", fraction: 0.2 };
      }
      proposals.push(shot);
      return { id, beatIds: trace.storyBeatIds, weight: 1, framing: number % 2 ? "Plano de reacción" : "Plano de foco y contexto",
        ...(index === 0 ? { lighting: "day" as const } : {}), slots: structuredClone(choice.slots) };
    });
    direction.scenes.push({ ...parent, requirementIds: trace.requirementIds, continuity: `continuity-${scene.id}`,
      typologies: [typologies[index]!], constraints: [...new Set(trace.requirementIds.flatMap((id) =>
        narrative.sceneRequirements.find((item) => item.id === id)?.constraints ?? []))], shots,
      ...(index > 0 ? { previousSceneId: locked.scenes[index - 1]!.id } : {}),
      ...(index + 1 < locked.scenes.length ? { nextSceneId: locked.scenes[index + 1]!.id } : {}),
    });
  }
  const recipes: SceneRecipe[] = [{ template: loaded.recipe.reference!, sceneId: locked.scenes[1]!.id,
    shots: [proposals.find(({sceneId})=>sceneId === locked.scenes[1]!.id)!] }];
  const claims = narrative.storyBeats.filter(({ datasetIds }) => datasetIds.length).map(({ id }) => ({
    id: "claim-adoption", beatId: id, source: "dataset:serie", statement: "6 y 12 equipos en el fixture sintético",
  }));
  const calls: { stage: string; ids: readonly string[]; repair: boolean }[] = [];
  const provider: CinematicProvider = {
    async direction(turn) {
      calls.push({ stage: "direction", ids: turn.shotIds, repair: turn.repair });
      return { value: cinematicOutput.direction.encode(direction), usage: null, sessionId: null, model: "cp-03-simulated" };
    },
    async shots(turn) {
      calls.push({ stage: "shots", ids: turn.shotIds, repair: turn.repair });
      return { value: cinematicOutput.shots.encode({ shots: turn.shotIds.map((id) => proposals.find((shot) => shot.id === id)!) }),
        usage: null, sessionId: null, model: "cp-03-simulated" };
    },
  };
  return { ...loaded, brief: sourceBrief, work: work(), direction, format, proposals, recipes, claims, providers: { CODEX_SDK: provider }, calls,
    budgetFor: simulatedCinematicBudget, signal: new AbortController().signal, router };
}

/** CP-00 media and measured word alignment reused as-is. Only the visual interpretation changes. */
export function measuredCinematicFixture(source: CinematicPlan) {
  const raw = parseContract("creative-plan", JSON.parse(readFileSync(new URL("../../../examples/narrated-word-anchor.json", import.meta.url), "utf8")));
  const input = (registryBridge({ operation: "inputs", plan: raw, brief: { ...brief, topic: raw.title,
    objective: raw.narrative, targetDurationSeconds: 7, constraints: [], datasets: [], script: raw.scenes[0]!.narration } }) as { locked: CreativePlan }).locked;
  const audio = JSON.parse(readFileSync(new URL("../../../examples/results/narrated-word-anchor.narration.json", import.meta.url), "utf8")) as MeasuredNarration;
  const seed = source.direction.scenes.find(({ sceneId }) => sceneId === "code")!;
  const shot = structuredClone(source.shots.find(({ sceneId }) => sceneId === seed.sceneId)!);
  const scene = input.scenes[0]!;
  const trace = scene.narrativeTrace!;
  shot.sceneId = scene.id;
  shot.beatIds = trace.storyBeatIds;
  for (const layer of shot.layers) {
    const previous = raw.scenes[0]!.layers.find(({ componentId }) => componentId === layer.resource.componentId);
    if (previous) layer.props = previous.props;
  }
  shot.actions = [{ id: "reveal", slotId: shot.layers[0]!.slotId, beatId: shot.beatIds[0]!, event: "show",
    at: { kind: "word", reference: "tecnologia-w5", relation: "ON_START" } }];
  const cinematic: CinematicPlan = { ...source, direction: { ...source.direction, scenes: [{ ...seed, sceneId: shot.sceneId }] },
    shots: [shot], assignments: [{ ...source.assignments.find(({ sceneId }) => sceneId === seed.sceneId)!, sceneId: shot.sceneId }] };
  cinematic.direction.beats = input.narrativeLayout!.storyBeats.map((beat) => ({ beatId: beat.id, visualEvent: beat.narrativePurpose, claimIds: [] }));
  cinematic.direction.entities = [];
  cinematic.direction.constraints = [];
  cinematic.direction.scenes = [{ sceneId: scene.id, directionId: source.direction.id, beatIds: trace.storyBeatIds,
    requirementIds: trace.requirementIds, typologies: ["tecnico-consola"], constraints: [], continuity: "measured-narration",
    shots: seed.shots.map((spec) => ({ ...spec, beatIds: trace.storyBeatIds })) }];
  const assignment = cinematic.assignments[0]!;
  delete assignment.recipe;
  assignment.strategy = "B";
  return { input, audio, cinematic };
}
