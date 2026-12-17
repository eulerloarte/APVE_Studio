import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import {
  normalizeTypologies, parseContract, type CinematicPlan, type CinematicShot, type CreativeWorkUnit,
  type GlobalVisualDirection, type NarrativeSegment, type ResourceManifest, type StoredTypology, type TokenBudget,
} from "@apve/contracts";
import { contentHash, snapshotBuiltins } from "@apve/scene-compiler";
import { runCinematicComposition } from "../src/cinematic-composition.js";
import { cinematicOutput } from "../src/structured.js";
import { runControlledContext, simulatedCinematicBudget } from "../test/controlled-context.js";
import { briefFor, scenesFor, type Fixture } from "./corpus.js";
import { hash } from "./trace.js";
import { BenchmarkBridge } from "./bridge.js";

type Case = { code: string; fixture: string; typology: StoredTypology; fault?: string; twoShotsFor?: string };
type Prepared = { normalized: unknown; timings: Record<string, number>; segments: NarrativeSegment[] };
type Editorial = { narrative: unknown; speech: unknown; audio: unknown; timings: Record<string, number> };
type Assembly = { assembly: unknown; timings: Record<string, number> };

const { values } = parseArgs({ options: {
  protocol: { type: "string" }, out: { type: "string" }, artifacts: { type: "string" },
  case: { type: "string" }, optimized: { type: "boolean" },
} });
if (!values.protocol || !values.out) throw new Error("Se requieren --protocol y --out");
const experiment = JSON.parse(await readFile(values.protocol, "utf8")) as { cases: Case[] };
const corpus = JSON.parse(await readFile(new URL("./cases.json", import.meta.url), "utf8")) as Fixture[];
const registryData = JSON.parse(await readFile(new URL(
  "../../../src/apve/modules/registry/builtin_resources.json", import.meta.url,
), "utf8")) as { resources: unknown[] };
const catalogSource = registryData.resources.map((item) => parseContract("resource-manifest", item));
const python = fileURLToPath(new URL(process.platform === "win32"
  ? "../../../.venv/Scripts/python.exe" : "../../../.venv/bin/python", import.meta.url));
const bridgeStarted = performance.now();
await using bridge = new BenchmarkBridge(python, fileURLToPath(new URL("./checkpoints.py", import.meta.url)));
await bridge.request({ action: "ping" });
const bridgeStartupMs = performance.now() - bridgeStarted;
const full: TokenBudget = { maxCalls: 6, maxRepairs: 1, targetTokens: 24000, maxCandidates: 12,
  maxContextTokens: 14000, maxSeconds: 30, maxConcurrency: 1, allowAssetExtension: false };

function visualFixture(plan: ReturnType<typeof parseContract<"creative-plan">>, fixture: Fixture, scenario: Case,
  catalog: ResourceManifest[], constraints: string[]) {
  const layout = plan.narrativeLayout!;
  const direction: GlobalVisualDirection = {
    id: "fixture-direction", style: "Editorial", rhythm: "Secuencia de demostraciones",
    format: { width: 1080, height: 1920, fps: 30, safeInset: 0.12 },
    constraints, entities: [], scenes: [],
    beats: layout.storyBeats.map((beat) => ({ beatId: beat.id, visualEvent: beat.narrativePurpose, claimIds: [] })),
  };
  const shots: CinematicShot[] = [];
  const niches = scenario.typology === "hibrido"
    ? normalizeTypologies(["comparativa-negocios", "analisis-y-guia"])
    : normalizeTypologies([scenario.typology]);
  for (const [index, scene] of plan.scenes.entries()) {
    const expected = fixture.scenes.find(({ id }) => id === scene.id)!;
    const resource = catalog.find(({ id }) => id === expected.layer.componentId)!;
    const trace = scene.narrativeTrace!;
    const character = resource.capabilities.includes("character") && typeof expected.layer.props.name === "string"
      ? { id: "character-" + scene.id, kind: "character" as const, label: expected.layer.props.name } : undefined;
    if (character) direction.entities.push(character);
    const sceneId = scene.id;
    const spec = {
      sceneId, directionId: direction.id, beatIds: trace.storyBeatIds,
      requirementIds: trace.requirementIds, constraints, typologies: niches,
      continuity: sceneId, shots: [] as GlobalVisualDirection["scenes"][number]["shots"],
      ...(index > 0 ? { previousSceneId: plan.scenes[index - 1]!.id } : {}),
      ...(index + 1 < plan.scenes.length ? { nextSceneId: plan.scenes[index + 1]!.id } : {}),
    };
    const pose = { x: 0.5, y: 0.5, scale: 1, opacity: 1 };
    for (let take = 0; take < (sceneId === scenario.twoShotsFor ? 2 : 1); take++) {
      const id = sceneId + "-take-" + (take + 1);
      spec.shots.push({ id, weight: 1, framing: take ? "Segundo encuadre" : "Encuadre inicial",
        beatIds: trace.storyBeatIds, slots: [{ id: "main", capabilities: resource.capabilities,
          actions: [], purpose: expected.purpose,
          textRationale: "El recurso muestra la intención declarada de la escena.",
          ...(character ? { entityId: character.id } : {}),
        }],
      });
      shots.push({ id, sceneId, directionId: direction.id, beatIds: trace.storyBeatIds,
        ...(take ? { camera: { preset: "camera.zoom" } } : {}), actions: [],
        layers: [{ slotId: "main", resource: { componentId: resource.id, version: resource.version },
          props: expected.layer.props, initial: pose, final: pose }],
      });
    }
    direction.scenes.push(spec);
  }
  return { direction, shots };
}

function summarize(cinematic: CinematicPlan, sceneCount: number, fixture: Fixture) {
  const identities = cinematic.direction.entities.map(({ id, label }) => ({
    id, label,
    references: cinematic.direction.scenes.flatMap(({ shots }) => shots)
      .filter((shot) => shot.slots.some((slot) => slot.entityId === id)).map((shot) => shot.id),
  }));
  return { sceneCount, shotCount: cinematic.shots.length, identities, multiShotScenes: cinematic.direction.scenes
    .filter((scene) => scene.shots.length > 1).map((scene) => scene.sceneId), fixture: fixture.id };
}

async function run(scenario: Case) {
  const started = performance.now();
  const fixture = corpus.find(({ id }) => id === scenario.fixture)!;
  const brief = briefFor(fixture, full);
  const productionId = "cp05-" + scenario.code.toLowerCase();
  const selected = new Set(fixture.scenes.map((scene) => scene.layer.componentId));
  const catalog = catalogSource.filter(({ id, status }) => selected.has(id) && status === "APPROVED");
  const prepared = await bridge.request<Prepared>({ action: "prepare", brief });
  const draft = scenesFor(fixture, brief, prepared.segments);
  const calls: { stage: string; operation: string; estimatedTokens: number; promptBytes: number; schemaBytes: number;
    promptSha256: string; schemaSha256: string; skills: string[]; fixtureReceipt: { input: number; output: number; cache: number; reasoning: null } | null }[] = [];
  const scripted = { input: 120, output: 45, cache: 0, reasoning: null } as const;
  const promptBytes = (stage: string, prompt: string, schema: object) => ({
    stage, promptBytes: Buffer.byteLength(prompt), schemaBytes: Buffer.byteLength(JSON.stringify(schema)),
    promptSha256: hash(prompt), schemaSha256: hash(JSON.stringify(schema)),
  });
  const unit = (stage: "T01" | "T06", budget: TokenBudget) => parseContract("creative-work-unit", {
    schemaVersion: "1.0.0", id: productionId + "-" + stage, revision: 1, productionId, productionVersion: 1,
    executionVersion: 1, targetPlanVersion: 1, stage, key: "production", state: "RUNNING", attempt: 1,
    dependencyHash: hash(JSON.stringify([brief, stage])),
    inputs: [], outputs: [], provider: "CODEX_SDK", skills: [], validations: [], errors: [],
    budget, provenance: "SIMULATED",
  } satisfies CreativeWorkUnit);
  const startNarrative = performance.now();
  let proposal: unknown;
  if (!fixture.script) {
    const observed: ReturnType<typeof promptBytes>[] = [];
    const outcome = await runControlledContext({ brief, creativeWorkUnit: unit("T01", full), narrativeSegments: prepared.segments }, {
      schemaVersion: "1.0.0", narrative: fixture.objective,
      units: draft.map((scene) => ({
        id: scene.id, narrativePurpose: scene.narrativePurpose, narration: scene.narration,
        estimatedDurationSeconds: scene.targetDurationSeconds, datasetIds: scene.datasetIds ?? [],
        intent: scene.intent ?? {},
      })),
    }, new AbortController().signal, (prompt, schema) => observed.push(promptBytes("T01", prompt, schema)));
    if (!outcome) throw new Error("Falta la narrativa simulada");
    proposal = outcome.proposal;
    calls.push({ ...observed[0]!, estimatedTokens: outcome.receipt.usage!.contextTokensEstimated!,
      operation: "narrative", skills: outcome.receipt.skills.map(({ id }) => id), fixtureReceipt: scripted });
  }
  const narrativeWorkerMs = performance.now() - startNarrative;
  const editorial = await bridge.request<Editorial>({ action: "editorial", normalized: prepared.normalized, proposal, productionId });
  const locked = parseContract("narrative-plan", editorial.narrative).plan;
  const visual = visualFixture(locked, fixture, scenario, catalog, brief.constraints ?? []);
  const enveloped: ReturnType<typeof promptBytes>[] = [];
  const firstStageTokens = calls[0]?.estimatedTokens ?? 0;
  const remaining = { ...full, maxCalls: full.maxCalls - calls.length, targetTokens: full.targetTokens - firstStageTokens };
  let injected = false;
  const turn = (value: unknown) => ({ value, model: "fixed-fixture-v1", usage: null, sessionId: null });
  const result = await runCinematicComposition({
    brief, locked, work: unit("T06", remaining), claims: [], format: visual.direction.format, catalog,
    budgetFor: simulatedCinematicBudget,
    registry: snapshotBuiltins(), signal: new AbortController().signal,
    sceneSharedEnvelopes: values.optimized === true,
    router: (queries) => bridge.request({ action: "route", catalog, queries }),
    onEnvelope: (stage, prompt, schema) => enveloped.push(promptBytes(stage, prompt, schema)),
    providers: { CODEX_SDK: {
      async direction() { return turn(cinematicOutput.direction.encode(visual.direction)); },
      async shots({ shotIds, repair }) {
        const shots = structuredClone(visual.shots.filter(({ id }) => shotIds.includes(id)));
        if (scenario.fault && !repair && !injected) {
          shots[0]!.layers[0]!.resource.componentId = "fixture.replacement-needed";
          injected = true;
        }
        return turn(cinematicOutput.shots.encode({ shots }));
      },
    } },
  });
  (result.trace ?? []).forEach((row, index) => calls.push({ ...enveloped[index]!, estimatedTokens: row.estimatedTokens,
    operation: row.repair ? "repair" : "plan", skills: row.skills.map(({ id }) => id),
    fixtureReceipt: row.repair ? null : scripted }));
  if (result.status !== "VALIDATED") return { id: fixture.id, code: scenario.code, passed: false,
    stage: result.status, reason: "reason" in result ? result.reason : "BLOCKED_CAPABILITY", calls };
  const assembly = await bridge.request<Assembly>({
    action: "assemble", productionId, budget: full,
    outputs: { T00: prepared.normalized, T01: editorial.narrative, T02: editorial.speech,
      T03: editorial.audio, T04: { objective: brief.objective, style: null, constraints: brief.constraints ?? [] },
      T05: catalog, T06: result.plan, T07: result.compiled },
  });
  const validated = parseContract("creative-assembly", assembly.assembly);
  const elapsed = { planningMs: performance.now() - started,
    stagesMs: { ...prepared.timings, ...editorial.timings, T01ContextMs: narrativeWorkerMs,
      ...result.timingMs, ...assembly.timings } };
  if (values.artifacts && validated.plan) {
    const root = join(values.artifacts, fixture.id, "sequential");
    await mkdir(root, { recursive: true });
    await writeFile(join(root, "artifacts.json"), JSON.stringify({ brief, plan: validated.plan, dsl: result.compiled }) + "\n", { flag: "wx" });
  }
  return { id: fixture.id, code: scenario.code, passed: validated.validation.status === "VALIDATED", validation: validated.validation,
    coverage: validated.coverage, planSha256: validated.plan ? contentHash(validated.plan) : null,
    timelineSha256: contentHash(result.compiled), assemblySha256: validated.manifest.contentHash,
    registrySnapshot: result.compiled.registrySnapshot.id, durationFrames: result.compiled.durationInFrames,
    editorialSha256: contentHash(locked), resources: result.plan.assignments.flatMap(({ slots }) => slots.map(({ resource }) => resource)),
    visual: summarize(result.plan, locked.scenes.length, fixture),
    elapsed, calls, retries: 0, reusedCheckpoints: 0,
  };
}

const selected = experiment.cases.filter((item) => !values.case || values.case.split(",").includes(item.fixture));
if (!selected.length) throw new Error("Caso desconocido");
const results = [];
for (const scenario of selected) {
  try { results.push(await run(scenario)); }
  catch (error) {
    results.push({ id: scenario.fixture, code: scenario.code, passed: false,
      reason: error instanceof Error ? error.message.split("\n")[0] : "EVALUATION_FAILED" });
  }
}
await mkdir(dirname(values.out), { recursive: true });
await writeFile(values.out, JSON.stringify({ mode: "simulated", provider: experiment.cases.length ? "CODEX_SDK" : null,
  variant: values.optimized ? "scene-shared" : "standard", bridgeStartupMs, results }, null, 2) + "\n", { flag: "wx" });
process.exitCode = Number(results.some(({ passed }) => !passed));
