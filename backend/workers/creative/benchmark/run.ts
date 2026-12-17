import { mkdir, mkdtempDisposable, readdir, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import {
  parseContract, type CreativePlan, type NarrativeSegment,
} from "@apve/contracts";
import { compilePlan, CompileError, contentHash } from "@apve/scene-compiler";
import { planNarrative } from "../src/narrative.js";
import { candidateCatalog, planProduction } from "../src/plan.js";
import { ProviderError, type AudiovisualProvider } from "../src/provider.js";
import { stageCreativeSkills } from "../src/skills.js";
import { creativeOutput } from "../src/structured.js";
import { BenchmarkTrace, hash } from "./trace.js";
import { briefFor, scenesFor, type Fixture } from "./corpus.js";
import { BenchmarkBridge } from "./bridge.js";

type Route = "monolithic" | "sequential";
type Prepared = { brief: unknown; segments: NarrativeSegment[]; locked: unknown };

const { values } = parseArgs({ options: {
  out: { type: "string" }, case: { type: "string" }, "max-calls": { type: "string", default: "3" },
  "monolithic-only": { type: "boolean" }, "artifact-dir": { type: "string" },
} });
const maxCalls = Number(values["max-calls"]);
if (values["max-calls"]?.trim() === "" || !Number.isInteger(maxCalls) || maxCalls < 0 || maxCalls > 6
    || (maxCalls > 3 && !values["monolithic-only"])) {
  throw new Error("--max-calls debe estar entre 0 y 3, o hasta 6 en la comparación monolítica CP-05");
}
const limits = {
  maxCalls, maxRepairs: 1, targetTokens: 24000, maxCandidates: 12,
  maxContextTokens: 14000, maxSeconds: 30, maxConcurrency: 1, allowAssetExtension: false,
};
const manifestSource = new URL("../../../src/apve/modules/registry/builtin_resources.json", import.meta.url);
const { resources } = JSON.parse(await readFile(manifestSource, "utf8")) as { resources: unknown[] };
const catalogSource = resources.map((value) => parseContract("resource-manifest", value));
const python = fileURLToPath(new URL(process.platform === "win32"
  ? "../../../.venv/Scripts/python.exe" : "../../../.venv/bin/python", import.meta.url));
const bridgeStarted = performance.now();
await using bridge = new BenchmarkBridge(python, fileURLToPath(new URL("./handoff.py", import.meta.url)));
await bridge.request({ action: "ping" });
const bridgeStartupMs = performance.now() - bridgeStarted;

async function evaluate(fixture: Fixture, route: Route) {
  const trace = new BenchmarkTrace(limits, values["monolithic-only"]);
  const signal = new AbortController().signal;
  const contracts = { brief: false, creativeNarrative: "not-evaluated", creativePlan: false, compiledVideoDsl: false };
  const stagedSkills: { id: string; bytes: number; sha256: string }[] = [];
  let stage = "prepare";
  const started = performance.now();
  try {
    const prepared = await bridge.request<Prepared>({ action: "prepare", brief: briefFor(fixture, limits), route });
    const brief = parseContract("production-brief", prepared.brief);
    contracts.brief = true;
    const { segments, locked: definitive } = prepared;
    const expectedScenes = scenesFor(fixture, brief, segments);
    const draft: CreativePlan = {
      schemaVersion: "1.0.0", title: fixture.topic, narrative: fixture.objective, scenes: expectedScenes,
    };
    const ids = new Set(fixture.scenes.map(({ layer }) => layer.componentId));
    const catalog = candidateCatalog(catalogSource.filter(({ id }) => ids.has(id)), brief);
    let skillSize = 0;
    let locked: CreativePlan | undefined;
    if (route === "monolithic") {
      await using workspace = await mkdtempDisposable(join(tmpdir(), "apve-cp00-"));
      skillSize = await stageCreativeSkills(workspace.path, brief, catalog);
      const folder = join(workspace.path, ".agents", "skills");
      for (const id of (await readdir(folder)).sort()) {
        const data = await readFile(join(folder, id, "SKILL.md"));
        stagedSkills.push({ id, bytes: data.length, sha256: hash(data) });
      }
    } else if (definitive) {
      locked = parseContract("creative-plan", definitive);
      contracts.creativeNarrative = "deterministic-script";
    } else {
      stage = "narrative";
      const codec = creativeOutput.narrative;
      const proposal = await planNarrative(brief, segments, {
        async generateNarrative(prompt, callSignal) {
          return trace.receipt("narrative", prompt, codec.schema, () => codec.decode(codec.encode({
            schemaVersion: "1.0.0", narrative: draft.narrative,
            units: draft.scenes.map((scene) => ({
              id: scene.id, narrativePurpose: scene.narrativePurpose, intent: scene.intent ?? {},
              ...(scene.narration ? { narration: scene.narration } : {}),
              datasetIds: scene.datasetIds ?? [], estimatedDurationSeconds: scene.targetDurationSeconds,
            })),
          })), callSignal);
        },
      }, trace, signal);
      locked = parseContract("creative-plan", await bridge.request({ action: "narrative", brief, value: proposal }));
      contracts.creativeNarrative = "validated";
    }

    stage = "plan";
    const planCodec = locked ? creativeOutput.composition(locked) : creativeOutput.plan;
    const repairCodec = locked ? creativeOutput.compositionRepair(locked) : creativeOutput.repair;
    const proposal = structuredClone(draft);
    const first = proposal.scenes[0]!;
    if (fixture.repair) first.layers[0]!.componentId = "fixture.replacement-needed";
    const provider: AudiovisualProvider = {
      async generatePlan(prompt, callSignal) {
        return trace.receipt("plan", prompt, planCodec.schema, () => planCodec.decode(planCodec.encode(proposal)), callSignal);
      },
      async repairScene(prompt, callSignal) {
        const scene = draft.scenes[0]!;
        return trace.receipt("repair", prompt, repairCodec.schema, () => repairCodec.decode(repairCodec.encode(scene)), callSignal);
      },
    };
    const planned = await planProduction({ brief, catalog, provider, skillSize, budget: trace, signal,
      ...(locked ? { narrativePlan: locked } : { narrativeSegments: segments }),
    });
    const plan = parseContract("creative-plan", await bridge.request({
      action: locked ? "compose" : "monolithic", brief, value: planned, locked,
    }));
    contracts.creativePlan = true;

    stage = "compile";
    const compilationStarted = performance.now();
    const dsl = compilePlan(plan);
    const elapsed = {
      planningMs: compilationStarted - started,
      compilationMs: performance.now() - compilationStarted,
    };
    contracts.compiledVideoDsl = true;
    const clips = dsl.tracks.filter(({ kind }) => kind === "visual").flatMap((track) => track.clips);
    const coverage = fixture.scenes.map(({ id, layer }) => {
      const clip = clips.find((item) => item.id.startsWith(`${id}:`) && item.component?.componentId === layer.componentId);
      const table = brief.datasets?.[0];
      const binding = !!layer.props.dataset;
      const rows = fixture.rows ?? [];
      const values = layer.componentId === "data.bar-chart-3d" ? {
        values: rows.map(({ value }) => value), labels: rows.map(({ label }) => label),
      } : { data: rows };
      return {
        id, expectedComponent: layer.componentId, covered: !!clip,
        bindingPreserved: binding ? !!clip && clip.props?.unit === fixture.unit
          && clip.props?.source === table?.source?.name
          && Object.entries(values).every(([key, expected]) => contentHash(clip.props?.[key]) === contentHash(expected)) : null,
      };
    });
    const primaryMeasure = { scenes: coverage.length, covered: coverage.filter((entry) => entry.covered).length,
      datasetBindings: coverage.filter((entry) => entry.bindingPreserved !== null).length,
      preservedDatasetBindings: coverage.filter((entry) => entry.bindingPreserved).length,
      durationFrames: dsl.durationInFrames };
    const passed = coverage.every((entry) => entry.covered && entry.bindingPreserved !== false);
    if (values["artifact-dir"]) {
      const root = join(values["artifact-dir"], fixture.id, route);
      await mkdir(root, { recursive: true });
      await writeFile(join(root, "artifacts.json"), JSON.stringify({ brief, plan, dsl }, null, 2) + "\n", { flag: "wx" });
    }
    return { route, passed, contracts, coverage, primaryMeasure, stage,
      ...(values["monolithic-only"] ? { elapsed } : {}),
      planSha256: contentHash(plan), dslSha256: contentHash(dsl), registrySnapshot: dsl.registrySnapshot.id,
      stagedSkills, calls: trace.calls };
  } catch (error) {
    const code = error instanceof ProviderError || error instanceof CompileError ? error.code : "HARNESS_STEP_FAILED";
    return { route, passed: false as const, contracts, stage, code, stagedSkills, calls: trace.calls };
  }
}

const fixturesUrl = new URL("./cases.json", import.meta.url);
const fixtureData = await readFile(fixturesUrl);
const allCases = JSON.parse(fixtureData.toString("utf8")) as Fixture[];
const selected = allCases.filter(({ id }) => values.case === undefined || values.case.split(",").includes(id));
if (!selected.length) throw new Error("Identificador de caso desconocido");

const results = [];
for (const fixture of selected) {
  const monolithic = await evaluate(fixture, "monolithic");
  if (values["monolithic-only"]) {
    results.push({ id: fixture.id, source: fixture.source, monolithic });
    continue;
  }
  const sequential = await evaluate(fixture, "sequential");
  results.push({ id: fixture.id, source: fixture.source, monolithic, sequential,
    comparison: monolithic.passed && sequential.passed ? {
      sameCoverage: contentHash(monolithic.coverage) === contentHash(sequential.coverage),
      sameDurationFrames: monolithic.primaryMeasure.durationFrames === sequential.primaryMeasure.durationFrames,
      providerCalls: [monolithic, sequential].map(({ calls }) => calls.filter((call) => call.providerInvoked).length),
      repairs: [monolithic, sequential].map(({ calls }) => calls.filter((call) => call.providerInvoked && call.operation === "repair").length),
    } : null,
  });
}
const output = JSON.stringify({ schemaVersion: 1, provider: "simulated", liveProviderCallLimit: 0,
  simulatedBudget: limits, fixturesSha256: hash(fixtureData),
  ...(values["monolithic-only"] ? { bridgeStartupMs } : {}), results }, null, 2) + "\n";
if (values.out) {
  await mkdir(dirname(values.out), { recursive: true });
  await writeFile(values.out, output, { flag: "wx" });
} else process.stdout.write(output);
process.exitCode = Number(results.some(({ monolithic, comparison }) => values["monolithic-only"]
  ? !monolithic.passed : !comparison?.sameCoverage || !comparison.sameDurationFrames));
