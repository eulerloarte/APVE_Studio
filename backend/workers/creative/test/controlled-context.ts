import { parseContract, type CreativeUnitReceipt, type CreativeWorkUnit, type JsonValue } from "@apve/contracts";
import { buildContextEnvelopes, buildNarrativeContext, type ContextShot } from "../src/context-envelope.js";
import { summarizeKnowledge } from "../src/creative-knowledge.js";
import { selectAudiovisualProvider, selectNarrativeProvider } from "../src/context-providers.js";
import { validateSceneSelection } from "../src/plan.js";
import { ProviderError, type NarrativeProvider, type Receipt } from "../src/provider.js";
import { creativeOutput } from "../src/structured.js";

function simulatedReceipt<T>(value: T, signal: AbortSignal): Receipt<T> {
  signal.throwIfAborted();
  return { value: structuredClone(value), usage: null, sessionId: null, model: "cp-01-simulated" };
}

export function simulatedNarrative(value: Awaited<ReturnType<NarrativeProvider["generateNarrative"]>>["value"]) {
  const calls: { operation: string; context: string }[] = [];
  return { calls, async generateNarrative(prompt: string, signal: AbortSignal) {
    const receipt = simulatedReceipt(value, signal);
    calls.push({ operation: "narrative", context: prompt });
    return receipt;
  } };
}

export class UnitBudget {
  private readonly deadline: AbortSignal;
  private active = false;
  private calls = 0;
  private repairs = 0;
  private estimate = 0;

  constructor(private readonly unit: CreativeWorkUnit) {
    this.deadline = AbortSignal.timeout(unit.budget.maxSeconds * 1000);
  }

  async invoke<T>(operation: "plan" | "narrative" | "repair", estimate: number,
    execute: (signal: AbortSignal) => Promise<Receipt<T>>, signal: AbortSignal) {
    const restricted = AbortSignal.any([signal, this.deadline]);
    restricted.throwIfAborted();
    const budget = this.unit.budget;
    if (!Number.isSafeInteger(estimate) || estimate < 1 || this.active
      || this.calls >= budget.maxCalls || estimate > budget.maxContextTokens
      || this.estimate + estimate > budget.targetTokens
      || (operation === "repair" && this.repairs >= Math.min(1, budget.maxRepairs))) {
      throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_UNIT_BUDGET_EXHAUSTED");
    }
    this.active = true;
    this.calls++;
    this.estimate += estimate;
    if (operation === "repair") this.repairs++;
    try {
      const result = await execute(restricted);
      restricted.throwIfAborted();
      return result;
    } finally {
      this.active = false;
    }
  }

  usage() {
    return parseContract("usage-report", {
      schemaVersion: "1.0.0", mode: "ASSISTED", productionId: this.unit.productionId,
      creativeCalls: this.calls, repairs: this.repairs, contextTokensEstimated: this.estimate,
      inputTokens: null, cachedInputTokens: null, outputTokens: null, llmApiCostUsd: null, audioApiCostUsd: 0,
    });
  }
}

export function simulatedCinematicBudget(work: CreativeWorkUnit) {
  const budget = new UnitBudget(work);
  return {
    invoke<T>(operation: "plan" | "repair", envelope: { estimatedTokens: number },
      execute: (signal: AbortSignal) => Promise<Receipt<T>>, signal: AbortSignal) {
      return budget.invoke(operation, envelope.estimatedTokens, execute, signal);
    },
    usage: () => budget.usage(),
  };
}

function data(value: object): JsonValue {
  return JSON.parse(JSON.stringify(value)) as JsonValue;
}

export async function runControlledContext(input: {
  brief: unknown;
  creativeWorkUnit?: unknown;
  narrativeSegments?: unknown;
  narrativePlan?: unknown;
  creativeCatalog?: unknown;
  creativeKnowledge?: unknown;
}, fixture: unknown, signal: AbortSignal, onNarrativeEnvelope?: (prompt: string, schema: object) => void) {
  const brief = parseContract("production-brief", input.brief);
  if (brief.mode === "MANUAL" || brief.mode === "TEMPLATE") return null;
  const unit = parseContract("creative-work-unit", input.creativeWorkUnit);
  if (brief.mode !== "ASSISTED" || unit.provenance !== "SIMULATED" || unit.state !== "RUNNING"
    || unit.provider === "LOCAL" || (unit.stage !== "T01" && unit.stage !== "T06")) {
    throw new Error("Se requiere un trabajo simulado de narrativa o composición");
  }
  const budget = new UnitBudget(unit);
  const base = { unit, direction: { objective: brief.objective, style: brief.visualStyle ?? null },
    constraints: brief.constraints ?? [] };
  const locked = unit.stage === "T06" ? parseContract("creative-plan", input.narrativePlan) : undefined;
  const shots: ContextShot[] | undefined = locked?.scenes.map((scene) => ({
    id: scene.narrativeTrace?.shots[0]?.id ?? scene.id, sceneId: scene.id,
    typologies: [], capabilities: scene.datasetIds?.length ? ["title", "chart"] : ["title"],
    continuity: "approved-narrative", pendingDecisions: scene.intent?.pendingDecisions ?? [],
    data: data({ scene, datasets: locked.datasets?.filter(({ id }) => scene.datasetIds?.includes(id)) }),
  }));
  const resources = Array.isArray(input.creativeCatalog) ? input.creativeCatalog.map((resource) =>
    parseContract("resource-manifest", resource)) : [];
  const result = unit.stage === "T01"
    ? await buildNarrativeContext(brief, unit, input.narrativeSegments, input.creativeKnowledge)
    : await buildContextEnvelopes({ ...base, ...(shots ? { shots } : {}), resources });
  if (result.status === "blocked") throw new ProviderError("NEEDS_REPAIR", "CREATIVE_CONTEXT_BUDGET_EXCEEDED");

  let proposal;
  if (unit.stage === "T01") {
    const fake = simulatedNarrative(parseContract("creative-narrative", fixture));
    const provider = selectNarrativeProvider({ [unit.provider]: fake }, unit.provider);
    const envelope = result.batches[0]!.envelope;
    onNarrativeEnvelope?.(envelope.prompt, envelope.outputSchema);
    const independent = await budget.invoke("narrative", envelope.estimatedTokens,
      (callSignal) => provider.generateNarrative(envelope.prompt, callSignal), signal);
    proposal = creativeOutput.narrative.decode(creativeOutput.narrative.encode(independent.value));
  } else {
    const full = parseContract("creative-plan", fixture);
    const codec = creativeOutput.composition(locked!);
    const byId = new Map(shots?.map((shot) => [shot.id, shot.sceneId]));
    const scenes = [];
    for (const { envelope } of result.batches) {
      const expected = new Set(envelope.shotIds.map((id) => byId.get(id)));
      const draft = { ...full, scenes: full.scenes.filter(({ id }) => expected.has(id)) };
      if (!draft.scenes.length || draft.scenes.length !== expected.size) throw new Error("Fixture incompleto para el lote");
      const fake = { async generatePlan(_prompt: string, signal: AbortSignal) {
        return simulatedReceipt(draft, signal);
      } };
      const provider = selectAudiovisualProvider({ [unit.provider]: fake }, unit.provider);
      const receipt = await budget.invoke("plan", envelope.estimatedTokens,
        (callSignal) => provider.generatePlan(envelope.prompt, callSignal), signal);
      const visual = codec.decode(codec.encode(receipt.value));
      const eligible = resources.filter(({ id, version }) => envelope.resourceReferences.some((reference) =>
        reference.id === id && reference.version === version));
      for (const scene of visual.scenes) validateSceneSelection(scene, eligible, brief);
      scenes.push(...visual.scenes);
    }
    proposal = parseContract("creative-plan", { ...locked, scenes });
  }
  const skills = [...new Map(result.batches.flatMap(({ envelope }) => envelope.skills)
    .map((reference) => [reference.id, reference])).values()];
  const used = summarizeKnowledge(result.batches.flatMap(({ envelope }) => envelope.knowledge));
  const receipt: CreativeUnitReceipt = { id: unit.id, revision: unit.revision, dependencyHash: unit.dependencyHash,
    ...(used.length ? { knowledge: used } : {}),
    skills, model: "cp-01-simulated", usage: budget.usage(), batches: result.batches.map(({ envelope, reason }, index) => ({
      id: `${unit.id}:batch-${index + 1}`, shotIds: envelope.shotIds, reason,
      estimatedTokens: envelope.estimatedTokens, skillIds: envelope.skills.map(({ id }) => id),
    })) };
  return { proposal, receipt };
}
