import { mkdtempDisposable, readdir, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { parseContract, type CreativePlan, type CreativeScene, type QualityReport } from "@apve/contracts";
import { describe, expect, test, vi } from "vitest";
import fixtures from "@apve/contracts/fixtures/valid";
import type { CreativeBudget, PlannerBudget } from "../src/budget.js";
import { candidateCatalog, planProduction } from "../src/plan.js";
import { checkCodexAvailability, ProviderError, verifyChatGPTLogin, type CreativeProvider, type Receipt } from "../src/provider.js";
import { stageCreativeSkills } from "../src/skills.js";
import { creativeOutput } from "../src/structured.js";

const receipt = <T,>(value: T): Receipt<T> => ({ value, usage: null, sessionId: "fixture-session", model: null });
const brief = parseContract("production-brief", {
  schemaVersion: "1.0.0", topic: "Automatización", objective: "Mostrar el proceso", audience: "Operadores",
  language: "es-PE", targetDurationSeconds: 60, mode: "ASSISTED", script: "Guion exacto del operador.",
});
const visual: CreativeScene = {
  id: "scene-a", narrativePurpose: "opening", narration: "Texto previo", strategy: "composition", targetDurationSeconds: 5,
  layers: [{ componentId: "typography.animated-title", version: "1.0.0", props: { text: "APVE" } }],
};
const plan: CreativePlan = { schemaVersion: "1.0.0", title: "APVE", narrative: "Ejemplo", scenes: [visual] };
const catalog = candidateCatalog(fixtures.filter((fixture) => fixture.contract === "resource-manifest").map((fixture) => fixture.value), brief);
const report = parseContract("quality-report", fixtures.find((fixture) => fixture.contract === "quality-report")?.value);

class FakeCreativeProvider implements CreativeProvider {
  generatePlan = vi.fn(async (): Promise<Receipt<CreativePlan>> => receipt(plan));
  repairScene = vi.fn(async (): Promise<Receipt<CreativeScene>> => receipt(visual));
  reviewVisual = vi.fn(async (): Promise<Receipt<QualityReport>> => receipt(report));
}

describe("Codex structured output", () => {
  test("projects, restores and validates plan and resource props against canonical schema", () => {
    const projected = creativeOutput.plan.encode(plan);
    expect(JSON.stringify(projected)).toContain("\\\"text\\\":\\\"APVE\\\"");
    expect(creativeOutput.plan.decode(projected)).toEqual(plan);
    const forged = { ...visual, targetDurationSeconds: -1 };
    expect(() => creativeOutput.repair.decode(creativeOutput.repair.encode(forged))).toThrow(/Invalid creative-plan/);
    expect(creativeOutput.review.decode(creativeOutput.review.encode(report))).toEqual(report);
  });
});

describe("creative worker policy", () => {
  const callSignal = new AbortController().signal;
  function ledger(operations: string[]): Pick<CreativeBudget, "run"> {
    return {
      run: async (operation, _tokens, _candidateCount, signal, invoke) => {
        operations.push(operation);
        return invoke(signal);
      },
    };
  }

  test("plans visual scenes with the measured T03 clock and without a token estimate", async () => {
    const sample = JSON.parse(await readFile(new URL("../../../docs/audits/cp-02/evidence/generated.json", import.meta.url), "utf8"));
    const editorial = parseContract("narrative-plan", sample.narrativePlan);
    const audio = parseContract("narration-timeline", sample.timeline);
    const provider = new FakeCreativeProvider();
    const candidate = catalog[0]!;
    provider.generatePlan.mockResolvedValueOnce(receipt({
      ...editorial.plan,
      scenes: editorial.plan.scenes.map((scene) => ({ ...scene, strategy: "composition", layers: visual.layers })),
    }));
    await planProduction({
      brief: parseContract("normalized-production-brief", sample.normalizedBrief).brief,
      narrativePlan: editorial.plan, measured: { editorial, audio }, catalog: [candidate], skillSize: 0,
      signal: callSignal, provider, budget: { async run(_operation, estimate, _candidates, signal, invoke) {
        expect(estimate).toBeUndefined();
        return invoke(signal);
      } },
    });
    const calls = provider.generatePlan.mock.calls as unknown as [string, AbortSignal][];
    const input = JSON.parse(calls[0]![0].split("\n").at(-1)!);
    expect(input).toMatchObject({ durationSource: "measured-voice", durationSeconds: audio.durationUs / 1_000_000 });
    expect(input.scenes[0].voiceWindow).toEqual({ startUs: audio.alignment?.segments[0]?.startUs, endUs: audio.alignment?.segments[0]?.endUs });
  });

  test("retries only the local reservation with a smaller composition catalog", async () => {
    const provider = new FakeCreativeProvider();
    const candidate = catalog[0]!;
    const attempts: number[] = [];
    const budget: PlannerBudget = {
      estimateContext: () => 1,
      run: async (_operation, _estimate, count, signal, invoke) => {
        attempts.push(count);
        if (count > 1) throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_BUDGET_EXHAUSTED");
        return invoke(signal);
      },
    };
    const locked:CreativePlan={...plan,scenes:[{...visual,intent:{composition:["Usar una transición de color."]}}]};
    provider.generatePlan.mockResolvedValueOnce(receipt(locked));
    const result = await planProduction({
      brief, narrativePlan:locked,
      catalog:[candidate,{...candidate,id:"typography.secondary"}], skillSize:0, signal:callSignal, provider, budget,
    });
    expect(attempts).toEqual([2,1]);
    expect(provider.generatePlan).toHaveBeenCalledOnce();
    const calls=provider.generatePlan.mock.calls as unknown as [string,AbortSignal][];
    expect(calls[0]?.[0]).toContain("Usar una transición de color.");
    expect(calls[0]?.[0]).toContain("Texto previo");
    expect(result).toEqual(locked);
  });

  test("repairs one scene under a separate reservation and preserves other scenes and the supplied script", async () => {
    const provider = new FakeCreativeProvider();
    const bad = { ...visual, layers: [{ componentId: "unknown.asset", version: "1.0.0", props: {} }] };
    provider.generatePlan.mockResolvedValueOnce(receipt({ ...plan, scenes: [bad, { ...visual, id: "scene-b" }] }));
    const operations: string[] = [];
    const content = await planProduction({ brief: {...brief, executionPolicy:"REVIEW_REQUIRED"}, catalog, signal: callSignal, provider, skillSize: 700, budget: ledger(operations) });
    expect(operations).toEqual(["plan", "repair"]);
    expect(provider.repairScene).toHaveBeenCalledTimes(1);
    expect(content.title).toEqual(brief.topic);
    expect(content.scenes.map((scene)=>scene.narration)).toEqual([undefined,undefined]);
    expect(content.scenes[1]).toMatchObject({ id: "scene-b", layers: visual.layers });
    expect(content.scenes.map((scene) => scene.targetDurationSeconds)).toEqual([30, 30]);
  });

  test("passes complementary references to the existing turn and keeps silent scenes explicit",async()=>{
    const provider=new FakeCreativeProvider();
    const reference={id:"script-0-25",sourceId:"script",start:0,end:25,text:brief.script!};
    provider.generatePlan.mockResolvedValueOnce(receipt({...plan,scenes:[
      {...visual,intent:{purpose:"Hook",sourceSegmentIds:[reference.id],entities:["operador"]}},
      {...visual,id:"silent",intent:{silent:true}},
    ]}));
    const result=await planProduction({
      brief:{...brief,creativePrompt:"Explica la mejora",narrativeDescription:"Primero el indicador, luego el resultado"},
      narrativeSegments:[reference],catalog,skillSize:0,signal:callSignal,provider,budget:ledger([]),
    });
    const request=provider.generatePlan.mock.calls as unknown as [string,AbortSignal][];
    expect(request[0]?.[0]).toContain("Primero el indicador");
    expect(request[0]?.[0]).toContain(reference.id);
    expect(result.scenes[0]?.intent?.sourceSegmentIds).toEqual([reference.id]);
    expect(result.scenes[1]?.intent?.silent).toBe(true);
    expect(result.scenes.every((scene)=>scene.narration===undefined)).toBe(true);
  });

  test("keeps the narration format expected by jobs created with an earlier workflow", async()=>{
    const provider=new FakeCreativeProvider();
    provider.generatePlan.mockResolvedValueOnce(receipt({...plan,scenes:[visual,{...visual,id:"scene-b"}]}));
    const result=await planProduction({brief,catalog,skillSize:0,signal:callSignal,provider,budget:ledger([]),legacyWorkflow:true});
    expect(result.scenes.map(({narration})=>narration)).toEqual([brief.script,undefined]);
  });

  test.each(["MANUAL","TEMPLATE"] as const)("%s mode obtains no provider reservation", async (mode) => {
    const provider = new FakeCreativeProvider();
    const operations: string[] = [];
    await expect(planProduction({
      brief: { ...brief, mode }, catalog, signal: callSignal, provider, skillSize: 0, budget: ledger(operations),
    })).rejects.toMatchObject({ code: "CREATIVE_MODE_DISABLED" });
    expect(operations).toHaveLength(0);
    expect(provider.generatePlan).not.toHaveBeenCalled();
  });

  test("passes data bindings through the compiler and rejects direct statistical values", async () => {
    const dataset = parseContract("dataset", {
      schemaVersion: "1.0.0", id: "ventas", title: "Ventas", source: { name: "Registro" },
      columns: [{ key: "periodo", label: "Periodo", kind: "category" }, { key: "ventas", label: "Ventas", kind: "number", unit: "unidades" }],
      rows: [{ periodo: "enero", ventas: 25 }, { periodo: "febrero", ventas: 20 }],
    });
    const chart = parseContract("resource-manifest", {
      ...catalog[0], id: "data.bar-chart", description: "Barras", tags: ["chart"],
    });
    const expected = {
      ...visual, datasetIds: [dataset.id], layers: [{
        componentId: chart.id, version: chart.version, props: { dataset: { id: dataset.id, labelKey: "periodo", valueKey: "ventas" } },
      }],
    };
    const provider = new FakeCreativeProvider();
    provider.generatePlan.mockResolvedValueOnce(receipt({ ...plan, scenes: [expected] }));
    const dataBrief = { ...brief, datasets: [dataset] };
    const options = { brief: dataBrief, catalog: [chart], signal: callSignal, provider, skillSize: 0, budget: ledger([]) };
    const output = await planProduction(options);
    expect(output.scenes[0]?.layers[0]?.props).toEqual(expected.layers[0]?.props);
    expect(output.datasets).toEqual([dataset]);
    const inaccurate = { ...expected, layers: [{ componentId: chart.id, version: chart.version, props: {
      data: [{ label: "enero", value: 5000 }], title: "Ventas", unit: "unidades", source: "Registro",
    } }] };
    provider.generatePlan.mockResolvedValueOnce(receipt({ ...plan, scenes: [inaccurate, { ...inaccurate, id: "other" }] }));
    await expect(planProduction(options)).rejects.toMatchObject({ code: "CREATIVE_SCENES_INVALID" });
  });

  test("stages only relevant local creative skills in SDK discovery directories", async () => {
    await using sandbox = await mkdtempDisposable(join(tmpdir(), "apve-skills-test-"));
    const bytes = await stageCreativeSkills(sandbox.path, {...brief,executionPolicy:"REVIEW_REQUIRED"}, catalog);
    const path = join(sandbox.path, ".agents", "skills");
    expect(bytes).toBeGreaterThan(0);
    expect(await readdir(path)).toContain("scene-planner");
    expect(await readdir(path)).toContain("narrative-planner");
    expect(await readdir(path)).not.toContain("component-builder");
    expect(await readFile(join(path, "scene-planner", "SKILL.md"), "utf8")).toContain("name: scene-planner");
  });

  test("checks the real CLI and rejects an unconfigured dedicated ChatGPT home", async () => {
    await using sandbox = await mkdtempDisposable(join(tmpdir(), "apve-auth-test-"));
    const error = verifyChatGPTLogin({ workspace: sandbox.path, home: sandbox.path }, callSignal);
    await expect(error).rejects.toBeInstanceOf(ProviderError);
    await expect(error).rejects.toMatchObject({ status: "WAITING_FOR_AUTH", code: "CODEX_AUTH_REQUIRED" });
  }, 12000);

  test("closes the account probe before disposing of its isolated empty CLI workspace", async () => {
    await using sandbox = await mkdtempDisposable(join(tmpdir(), "apve-readiness-test-"));
    await expect(checkCodexAvailability(
      {workspace:sandbox.path,home:sandbox.path},AbortSignal.timeout(12_000),
    )).rejects.toMatchObject({status:"WAITING_FOR_AUTH",code:"CODEX_AUTH_REQUIRED"});
  }, 15000);
});
