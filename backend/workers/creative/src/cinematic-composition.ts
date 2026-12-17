import { isDeepStrictEqual } from "node:util";
import {
  normalizeTypologies, parseContract, type AudioManifest, type CaptionTrack, type CinematicFormat, type CinematicPlan,
  type CinematicShot, type CreativePlan, type CreativeUnitReceipt, type CreativeWorkUnit, type GlobalVisualDirection,
  type JsonValue, type KnowledgeSuggestion, type KnowledgeUse, type ProductionBrief, type RegistrySnapshot,
  type ResourceManifest, type StoryBeat, type UsageReport, type WordAlignment,
} from "@apve/contracts";
import { CinematicTimingError, compilePlan, contentHash } from "@apve/scene-compiler";
import type { WorkInput } from "@apve/messaging";
import { validateDirection, type ValidatedClaim } from "./cinematic-direction.js";
import { resourceKey, routeCinematicResources, slotKey, type CinematicRouter, type SceneRecipe } from "./cinematic-routing.js";
import { buildContextEnvelopes, type ContextShot } from "./context-envelope.js";
import { selectAudiovisualProvider } from "./context-providers.js";
import { loadSkillRegistry, resolveSkills } from "./context-skills.js";
import { knowledgeUse, readKnowledge, selectKnowledge, summarizeKnowledge, titleRecipe } from "./creative-knowledge.js";
import { validateSceneSelection } from "./plan.js";
import { ProviderError, type Receipt } from "./provider.js";
import { cinematicOutput } from "./structured.js";

type CinematicTurn = (context: {
  prompt: string; schema: object; shotIds: readonly string[]; repair: boolean;
}, signal: AbortSignal) => Promise<Receipt<unknown>>;
export type CinematicProvider = { direction: CinematicTurn; shots: CinematicTurn };
type NarrationInput = { manifest: AudioManifest; alignment: WordAlignment; captions?: CaptionTrack };
export type MeasuredNarration = NarrationInput & { captions: CaptionTrack };
type ContextEnvelope = Extract<Awaited<ReturnType<typeof buildContextEnvelopes>>, { status: "ready" }>["batches"][number]["envelope"];

type CinematicBudget = {
  invoke<T>(operation: "plan" | "repair", envelope: ContextEnvelope,
    execute: (signal: AbortSignal) => Promise<Receipt<T>>, signal: AbortSignal): Promise<Receipt<T>>;
  usage(): UsageReport;
};

type Options = {
  brief: ProductionBrief;
  locked: CreativePlan;
  work: CreativeWorkUnit;
  claims: readonly ValidatedClaim[];
  format: CinematicFormat;
  registry: RegistrySnapshot;
  catalog: readonly ResourceManifest[];
  recipes?: readonly SceneRecipe[];
  knowledge?: readonly KnowledgeSuggestion[];
  narration?: NarrationInput;
  equivalences?: Readonly<Record<string, readonly string[]>>;
  router: CinematicRouter;
  providers: Partial<Record<"CODEX_SDK" | "CHATGPT", CinematicProvider>>;
  budgetFor: (work: CreativeWorkUnit) => CinematicBudget;
  signal: AbortSignal;
  sceneSharedEnvelopes?: boolean;
  onEnvelope?: (stage: "T04" | "T06", prompt: string, schema: object) => void;
};

/** Uses the same validated handoff and leased work input as creative.compose. */
export async function runControlledCinematic(
  input: Pick<WorkInput, "brief" | "narrativePlan" | "creativeWorkUnit" | "creativeCatalog" | "editorialCheckpoint" | "audioCheckpoint" | "creativeKnowledge">,
  options: Omit<Options, "brief" | "locked" | "work" | "catalog">,
) {
  const brief = parseContract("production-brief", input.brief);
  if (brief.mode === "MANUAL" || brief.mode === "TEMPLATE") return { status: "bypassed" as const };
  if (!Array.isArray(input.creativeCatalog)) throw new Error("Falta el catálogo aprobado del trabajo");
  const locked = parseContract("creative-plan", input.narrativePlan);
  const { claims: suppliedClaims, narration: suppliedNarration, ...planning } = options;
  const claims = input.editorialCheckpoint
    ? checkpointClaims(input.editorialCheckpoint, locked) : suppliedClaims;
  const narration = input.audioCheckpoint
    ? checkpointAudio(input.audioCheckpoint, brief.audioMode ?? "none") : suppliedNarration;
  return runCinematicComposition({ ...planning, brief, locked, claims,
    ...(input.creativeKnowledge !== undefined ? { knowledge: readKnowledge(input.creativeKnowledge) } : {}),
    ...(narration ? { narration } : {}),
    work: parseContract("creative-work-unit", input.creativeWorkUnit),
    catalog: input.creativeCatalog.map((item)=>parseContract("resource-manifest", item)),
  });
}

function checkpointClaims(source: unknown, locked: CreativePlan): ValidatedClaim[] {
  const checkpoint = parseContract("narrative-plan", source);
  if (checkpoint.status !== "READY" || !isDeepStrictEqual(checkpoint.plan, locked)) {
    throw new Error("La narrativa y el Claims Ledger pertenecen a revisiones distintas");
  }
  return checkpoint.claims.filter((claim) => claim.status === "VERIFIED")
    .flatMap((claim) => claim.beatIds.map((beatId) => ({
      id: claim.id, beatId, source: claim.evidenceIds.join(", "), statement: claim.statement,
    })));
}

function checkpointAudio(value: unknown, expectedMode?: ProductionBrief["audioMode"]): NarrationInput | undefined {
  const checkpoint = parseContract("narration-timeline", value);
  if (checkpoint.status !== "READY") throw new Error("La sincronización requiere un reloj validado");
  if (expectedMode && checkpoint.audioMode !== expectedMode) throw new Error("El audio no corresponde al brief fijado");
  return checkpoint.manifest && checkpoint.alignment ? {
    manifest: checkpoint.manifest, alignment: checkpoint.alignment,
    ...(checkpoint.captionPlan ? { captions: checkpoint.captionPlan } : {}),
  } : undefined;
}

export function resynchronizeControlled(input: Pick<WorkInput,
  "narrativePlan" | "audioCheckpoint" | "creativeWorkUnit" | "creativeSynchronization">) {
  const work = parseContract("creative-work-unit", input.creativeWorkUnit);
  if (work.stage !== "T07" || work.state !== "RUNNING" || work.provider !== "LOCAL" || work.budget.maxCalls !== 0) {
    throw new Error("La resincronización requiere una unidad T07 exclusivamente determinista");
  }
  const data = input.creativeSynchronization;
  if (!data || typeof data !== "object" || !("cinematic" in data) || !("registry" in data)) {
    throw new Error("Faltan la composición y el registro congelados");
  }
  const narration = checkpointAudio(input.audioCheckpoint);
  return compilePlan(input.narrativePlan, {
    cinematic: parseContract("cinematic-plan", data.cinematic),
    registry: parseContract("registry-snapshot", data.registry),
    ...(narration ? { narration } : {}),
  });
}

export function cinematicReceipt(work: CreativeWorkUnit, result: Extract<
  Awaited<ReturnType<typeof runCinematicComposition>>, { status: "VALIDATED" }
>, model: CreativeUnitReceipt["model"]) {
  const turns = result.trace.filter((turn) => !turn.repair);
  const skills = [...new Map(turns.flatMap((turn) => turn.skills).map((ref) => [ref.id, ref])).values()];
  const receipt: CreativeUnitReceipt = {
    id: work.id, revision: work.revision, dependencyHash: work.dependencyHash,
    model, skills, usage: result.usage,
    ...(result.knowledge.length ? { knowledge: result.knowledge } : {}),
    batches: turns.map((turn, index) => ({
      id: String(work.id) + ":batch-" + (index + 1), shotIds: [...turn.shotIds],
      reason: turn.stage === "T04" ? "production-scope" : turn.reason as CreativeUnitReceipt["batches"][number]["reason"],
      estimatedTokens: turn.estimatedTokens, skillIds: turn.skills.map(({ id }) => id),
    })),
  };
  return { receipt, handoff: parseContract("cinematic-handoff", {
    schemaVersion: "1.0.0", workUnitId: work.id, workRevision: work.revision,
    dependencyHash: work.dependencyHash, cinematic: result.plan, synchronized: result.compiled,
  }) };
}

function datum(input: unknown) { return JSON.parse(JSON.stringify(input)) as JsonValue; }

function checkRedirection(previous: GlobalVisualDirection, next: GlobalVisualDirection, missing: ReadonlySet<string>,
  allowed: Readonly<Record<string, readonly string[]>>) {
  const restored = structuredClone(next);
  for (const [index, scene] of restored.scenes.entries()) {
    const original = previous.scenes[index];
    for (const [shotIndex, shot] of scene.shots.entries()) for (const [slotIndex, slot] of shot.slots.entries()) {
      if (!missing.has(slotKey(shot.id, slot.id))) continue;
      const capabilities = original?.shots[shotIndex]?.slots[slotIndex]?.capabilities;
      if (!capabilities || slot.capabilities.length !== capabilities.length || capabilities.some((capability, i) =>
        capability !== slot.capabilities[i] && !allowed[capability]?.includes(slot.capabilities[i]!))) {
        throw new Error("La redirección cambió una capacidad sin equivalencia aprobada");
      }
      slot.capabilities = capabilities;
    }
  }
  if (!isDeepStrictEqual(previous, restored)) throw new Error("La redirección alteró una decisión ajena al faltante");
}

/** T04–T07 inside the controlled creative.compose job. Narrative and audio are supplied, never generated here. */
export async function runCinematicComposition(options: Options) {
  const { brief, locked, work, claims, format, registry, catalog, router, signal } = options;
  if (brief.mode === "MANUAL" || brief.mode === "TEMPLATE") return { status: "bypassed" as const };
  if (work.provenance !== "SIMULATED" || work.state !== "RUNNING" || work.stage !== "T06" || work.provider === "LOCAL"
    || brief.mode !== "ASSISTED" || !locked.narrativeLayout) throw new Error("T04–T07 requieren un trabajo controlado con narrativa validada");
  if (brief.audioMode !== "none" && !options.narration) throw new Error("T07 requiere la alineación de audio existente");
  const provider = selectAudiovisualProvider(options.providers, work.provider);
  const budget = options.budgetFor(work);
  const timingMs = { T04: 0, T05: 0, T06: 0, T07: 0 };
  const inputHashes = { narrative: contentHash(locked), narration: options.narration ? contentHash(options.narration) : null };
  const trace: { stage: "T04" | "T06"; shotIds: readonly string[]; estimatedTokens: number; repair: boolean;
    skills: ContextEnvelope["skills"]; reason: string }[] = [];
  const base = { cinematic: true, constraints: brief.constraints ?? [],
    direction: datum({ style: brief.visualStyle, objective: brief.objective, format }) };
  const layout = locked.narrativeLayout;
  const durations = new Map(locked.scenes.map((scene) => [scene.id, scene.targetDurationSeconds]));
  const planByScene = new Map(locked.scenes.map((scene) => [scene.id, scene]));
  const declaredNiches = normalizeTypologies(brief.narrativeProfile?.typologies ?? []);
  const sceneNiches = new Map(locked.scenes.map(({ id, intent }) => {
    const inferred = normalizeTypologies(intent?.typology ? [intent.typology] : []);
    const relevant = declaredNiches.length ? inferred.filter((type) => declaredNiches.includes(type)) : inferred;
    return [id, relevant.length ? relevant : declaredNiches] as const;
  }));
  const productionNiches = normalizeTypologies([...declaredNiches, ...[...sceneNiches.values()].flat()]);
  const known = options.knowledge ?? [];
  const knowledge: KnowledgeUse[] = [];
  const beatPurposes = new Map(layout.storyBeats.map(({ id, purpose }) => [id, purpose]));
  const purposes = (ids: readonly string[] = []) => ids.map((id) => beatPurposes.get(id))
    .filter((purpose): purpose is StoryBeat["purpose"] => purpose !== undefined);

  async function call(stage: "T04" | "T06", envelope: ContextEnvelope, repair: boolean, reason: string) {
    const generate = stage === "T04" ? provider.direction : provider.shots;
    const result = await budget.invoke(repair ? "repair" : "plan", envelope,
      (callSignal) => {
        trace.push({ stage, shotIds: envelope.shotIds, skills: envelope.skills, estimatedTokens: envelope.estimatedTokens, repair, reason });
        knowledge.push(...envelope.knowledge);
        options.onEnvelope?.(stage, envelope.prompt, envelope.outputSchema);
        return generate({ prompt: envelope.prompt, schema: envelope.outputSchema, shotIds: envelope.shotIds, repair }, callSignal);
      }, signal);
    return result.value;
  }

  async function timed<T>(stage: keyof typeof timingMs, execute: () => T | Promise<T>) {
    const started = performance.now();
    try { return await execute(); }
    finally { timingMs[stage] += performance.now() - started; }
  }

  function direct(repair?: { direction: GlobalVisualDirection; missing: Record<string, string[]> }, diagnostic?: string) {
    return timed("T04", async () => {
    const directionKnowledge = repair ? [] : locked.scenes.flatMap((scene) => selectKnowledge(known, {
      stage: "T04", typologies: sceneNiches.get(scene.id) ?? [],
      beats: purposes(scene.narrativeTrace?.storyBeatIds), resources: catalog,
      ...(brief.visualStyle ? { theme: brief.visualStyle } : {}),
    }).map((suggestion) => ({ suggestion, sceneId: scene.id })));
    const context = await buildContextEnvelopes({ ...base, unit: { ...work, stage: "T04" },
      ...(directionKnowledge.length ? { knowledge: directionKnowledge } : {}),
      productionSignals: { typologies: productionNiches, decisions: [], capabilities: [...new Set(catalog.flatMap(({ capabilities }) => capabilities))] },
      data: datum(repair ? { direction: repair.direction.scenes.filter(({ sceneId }) => Object.hasOwn(repair.missing, sceneId)),
        visualDirectionId: repair.direction.id, missing: repair.missing, equivalences: options.equivalences ?? {} } : {
        beats: layout.storyBeats, requirements: layout.sceneRequirements, typologies: declaredNiches,
        scenes: locked.scenes.map(({ id, narrativeTrace }) => ({ id, narrativeTrace, typologies: sceneNiches.get(id) })),
        claims, dataFacts: layout.dataFacts, description: brief.narrativeDescription,
        alignment: options.narration?.alignment.segments.map(({ id, startUs, endUs }) => ({ id, startUs, endUs })),
        capabilities: [...new Set(catalog.flatMap((resource) => resource.capabilities))].sort(), diagnostic,
      }) });
    if (context.status !== "ready") throw new Error(`T04: ${context.reason}`);
    const output = await call("T04", context.batches[0]!.envelope, !!repair || !!diagnostic,
      repair ? "missing-capability" : diagnostic ? "invalid-direction" : "production-scope");
    const direction = cinematicOutput.direction.decode(output);
    validateDirection(direction, locked, brief, format, claims);
      return direction;
    });
  }

  let direction: GlobalVisualDirection;
  try {
    direction = await direct();
  } catch (error) {
    signal.throwIfAborted();
    if (error instanceof ProviderError) throw error;
    if (!trace.length || work.budget.maxRepairs < 1) return { status: "NEEDS_REPAIR" as const,
      reason: error instanceof Error ? error.message : "Dirección inválida", trace, inputHashes, usage: budget.usage() };
    try {
      direction = await direct(undefined, error instanceof Error ? error.message : "Dirección inválida");
    } catch (failure) {
      signal.throwIfAborted();
      return { status: "NEEDS_REPAIR" as const, reason: failure instanceof Error ? failure.message : "Dirección inválida",
        trace, inputHashes, usage: budget.usage() };
    }
  }
  const route = () => timed("T05", () => {
    const localRecipes = brief.constraints?.length || brief.narrativeDescription || direction.constraints.length ? []
      : direction.scenes.flatMap((scene) => {
        const current = planByScene.get(scene.sceneId);
        if (!current) return [];
        const match = selectKnowledge(known, { stage: "T05", typologies: scene.typologies,
          capabilities: scene.shots.flatMap((shot) => shot.slots.flatMap((slot) => slot.capabilities)),
          beats: purposes(scene.beatIds), resources: catalog, ...(scene.theme ? { theme: scene.theme } : {}),
        }).flatMap((suggestion) => {
          const recipe = titleRecipe(suggestion, scene, current, brief.topic);
          return recipe ? [recipe] : [];
        });
        return match;
      });
    return routeCinematicResources({ productionId: work.productionId, direction, catalog, durations, router,
      recipes: [...options.recipes ?? [], ...localRecipes] });
  });
  let routed = await route();
  const requests = () => routed.assignments.flatMap(({ request }) => request ? [request] : []);
  const initialRequests = requests();
  let redirectError: string | undefined;
  const missing = Object.fromEntries(routed.assignments.filter((item) => item.strategy === "C").map((item) => [item.sceneId, item.missing]));
  if (initialRequests.length && work.budget.maxRepairs > budget.usage().repairs
    && Object.values(missing).flat().some((capability) => options.equivalences?.[capability]?.length)) {
    try {
      const redirect = await direct({ direction, missing });
      const assigned = new Set(routed.assignments.flatMap(({ slots }) => slots.map(({ shotId, slotId }) => slotKey(shotId, slotId))));
      const remaining = new Set(direction.scenes.flatMap(({ shots }) => shots.flatMap(({ id, slots }) =>
        slots.map((slot) => slotKey(id, slot.id)).filter((key) => !assigned.has(key)))));
      checkRedirection(direction, redirect, remaining, options.equivalences ?? {});
      direction = redirect;
      routed = await route();
    } catch (error) {
      signal.throwIfAborted();
      redirectError = error instanceof Error ? error.message : "Redirección inválida";
    }
  }
  if (requests().length) return { status: "BLOCKED_CAPABILITY" as const, direction, assignments: routed.assignments,
    requests: requests(), initialRequests, redirectError, trace, inputHashes, usage: budget.usage() };

  const byScene = new Map(direction.scenes.map((scene) => [scene.sceneId, scene]));
  const byId = new Map(routed.materialized.map((shot) => [shot.id, shot]));
  const requirements = new Map(direction.scenes.flatMap((scene) => scene.shots.map((shot) => [shot.id, shot] as const)));
  const local: ContextShot[] = direction.scenes.filter((scene) => routed.assignments.find(({ sceneId }) => sceneId === scene.sceneId)?.strategy === "B")
    .flatMap((scene) => scene.shots.map((shot) => {
      const sceneData = {
        directionId: direction.id, previous: scene.previousSceneId, next: scene.nextSceneId,
        datasets: locked.datasets?.filter(({ id }) => planByScene.get(scene.sceneId)?.datasetIds?.includes(id)),
      };
      const shotData = {
        requirement: shot,
        beats: direction.beats.filter(({ beatId }) => shot.beatIds.includes(beatId)),
        entities: direction.entities.filter(({ id }) => shot.slots.some(({ entityId }) => entityId === id)),
        assignment: routed.assignments.find(({ sceneId }) => sceneId === scene.sceneId)?.slots.filter(({ shotId }) => shotId === shot.id),
        timingRefs: options.narration?.alignment.words.filter(({ segmentId }) => segmentId === scene.sceneId)
          .map(({ wordId, segmentId, original }) => ({ wordId, segmentId, original })),
      };
      const scoped = scene.constraints.filter((constraint) => !direction.constraints.includes(constraint));
      const shared = { ...sceneData, ...(scoped.length ? { constraints: scoped } : {}) };
      const capabilities = [...new Set(shot.slots.flatMap(({ capabilities }) => capabilities))];
      const shotKnowledge = selectKnowledge(known, { stage: "T06", typologies: scene.typologies,
        capabilities, beats: purposes(shot.beatIds), resources: catalog, ...(scene.theme ? { theme: scene.theme } : {}),
      }).map((suggestion) => ({ suggestion, sceneId: scene.sceneId }));
      return {
        id: shot.id, sceneId: scene.sceneId, continuity: scene.continuity, typologies: scene.typologies,
        capabilities,
        ...(shotKnowledge.length ? { knowledge: shotKnowledge } : {}),
        pendingDecisions: ["camera", ...(shot.slots.some(({ actions }) => actions.length) ? ["transition"] : [])],
        ...(options.sceneSharedEnvelopes ? { projection: {
          sceneData: datum(shared), shotData: datum(shotData), compactData: datum({ ...shotData, ...shared }),
        } } : {}),
        data: datum({
          requirement: shot, directionId: sceneData.directionId, previous: sceneData.previous, next: sceneData.next,
          beats: shotData.beats, entities: shotData.entities, constraints: scene.constraints,
          assignment: shotData.assignment, timingRefs: shotData.timingRefs, datasets: sceneData.datasets,
        }),
      };
    }));
  const allowed = new Set(routed.assignments.flatMap(({ slots }) => slots.map(({ resource }) => resourceKey(resource))));
  const contextBase = { ...base, unit: work, direction: datum({ id: direction.id, style: direction.style, rhythm: direction.rhythm, format }),
    constraints: direction.constraints, resources: catalog.filter((item) => allowed.has(`${item.id}@${item.version}`)) };
  const context = local.length ? await timed("T06", () => buildContextEnvelopes({ ...contextBase, shots: local })) : undefined;
  if (context?.status === "blocked") return { status: "NEEDS_REPAIR" as const, reason: context.reason, trace, inputHashes, usage: budget.usage() };
  const batches = context?.batches ?? [];
  const repaired = new Set<ContextEnvelope>();

  function validateShot(shot: CinematicShot) {
    const scene = byScene.get(shot.sceneId);
    const lockedScene = planByScene.get(shot.sceneId);
    const spec = requirements.get(shot.id);
    if (!scene?.shots.includes(spec!) || !lockedScene || shot.directionId !== direction.id || shot.layers.length !== spec?.slots.length) {
      throw new Error(`Plano fuera de su escena o dirección: ${shot.id}`);
    }
    const assignment = routed.assignments.find(({ sceneId }) => sceneId === shot.sceneId)!;
    for (const layer of shot.layers) {
      const slot = spec.slots.find(({ id }) => id === layer.slotId);
      const pinned = assignment.slots.find(({ slotId, shotId }) => slotId === layer.slotId && shotId === shot.id);
      const actor = direction.entities.find(({ id }) => id === slot?.entityId);
      if (!slot || !pinned || resourceKey(pinned.resource) !== resourceKey(layer.resource)) throw new Error(`Capa incompatible: ${shot.id}/${layer.slotId}`);
      if (actor?.kind === "character" && layer.props.name !== actor.label) throw new Error(`Cambió la identidad visual de ${actor.id}`);
      if (spec.lighting && slot.capabilities.includes("world") && layer.props.lighting !== spec.lighting) throw new Error(`Iluminación no respetada: ${shot.id}`);
    }
    const { environment: _previousEnvironment, ...fixed } = lockedScene;
    void _previousEnvironment;
    validateSceneSelection({ ...fixed, strategy: "composition", layers: shot.layers.map(({ resource, props, slotId }) =>
      ({ ...resource, props, id: slotId })) }, catalog.filter((item) => allowed.has(`${item.id}@${item.version}`)),
    { ...brief, ...(locked.datasets ? { datasets: locked.datasets } : {}) });
  }

  function storeBatch(envelope: ContextEnvelope, reason: string, diagnostic?: string) {
    return timed("T06", async () => {
    let selected = envelope;
    if (diagnostic !== undefined) {
      repaired.add(envelope);
      const scope = local.filter(({ id }) => envelope.shotIds.includes(id)).map((shot) => ({
        ...shot, data: datum({ input: shot.data, diagnostic }),
        ...(shot.projection ? { projection: {
          ...shot.projection, shotData: datum({ input: shot.projection.shotData, diagnostic }),
          compactData: datum({ input: shot.projection.compactData, diagnostic }),
        } } : {}),
      }));
      const repair = await buildContextEnvelopes({ ...contextBase, shots: scope });
      if (repair.status !== "ready" || repair.batches.length !== 1) throw new Error("Reparación fuera del presupuesto de contexto");
      selected = repair.batches[0]!.envelope;
    }
    const proposal = cinematicOutput.shots.decode(await call("T06", selected, diagnostic !== undefined, reason));
    if (!isDeepStrictEqual(proposal.shots.map(({ id }) => id), envelope.shotIds)) throw new Error("Cambió el alcance del lote de shots");
    for (const shot of proposal.shots) validateShot(shot);
      for (const shot of proposal.shots) byId.set(shot.id, shot);
    });
  }

  const plan = () => parseContract("cinematic-plan", { schemaVersion: "1.0.0", direction,
    assignments: routed.assignments, shots: direction.scenes.flatMap((scene) => scene.shots.map((shot) => byId.get(shot.id))) });
  const compile = () => compilePlan(locked, { registry, cinematic: plan(), ...(options.narration ? { narration: options.narration } : {}) });
  try {
    for (const shot of routed.materialized) validateShot(shot);
    for (const { envelope, reason } of batches) {
      try { await storeBatch(envelope, reason); } catch (error) {
        signal.throwIfAborted();
        if (error instanceof ProviderError) throw error;
        await storeBatch(envelope, "invalid-shot", error instanceof Error ? error.message : "Lote inválido");
      }
    }
    let compiled;
    for (;;) {
      try { compiled = await timed("T07", compile); break; } catch (error) {
        if (!(error instanceof CinematicTimingError)) throw error;
        const failed = batches.find(({ envelope }) => envelope.shotIds.includes(error.shotId))?.envelope;
        if (!failed || repaired.has(failed)) throw error;
        await storeBatch(failed, "invalid-timing", error.message);
      }
    }
    const skillRegistry = await loadSkillRegistry();
    const motionSkills = await Promise.all(plan().shots.map(async (shot) => ({
      shotId: shot.id, manifest: (await resolveSkills(skillRegistry, { stage: "T07", typologies: byScene.get(shot.sceneId)!.typologies,
        capabilities: [...new Set(requirements.get(shot.id)!.slots.flatMap(({ capabilities }) => capabilities))],
        decisions: shot.transition ? ["transition"] : [] })).included.map(({ reference }) => reference),
    })));
    for (const { knowledgeRecipe } of routed.assignments) if (knowledgeRecipe) knowledge.push(knowledgeRecipe);
    const timingByScene = new Map<string, Set<string>>();
    for (const shot of plan().shots) {
      const scene = byScene.get(shot.sceneId)!;
      const used = timingByScene.get(shot.sceneId) ?? new Set<string>();
      if (used.size >= 2) continue;
      const spec = requirements.get(shot.id)!;
      const motion = selectKnowledge(known, { stage: "T07", typologies: scene.typologies,
        capabilities: spec.slots.flatMap((slot) => slot.capabilities), beats: purposes(shot.beatIds),
        resources: catalog, ...(scene.theme ? { theme: scene.theme } : {}),
      });
      for (const suggestion of motion) {
        if (used.has(suggestion.id)) continue;
        const { anchors, transition } = suggestion.fragment.parameters;
        if ((anchors?.length && anchors.every((kind) => shot.actions.some(({ at }) => at.kind === kind)))
          || (transition && isDeepStrictEqual(transition, shot.transition))) {
          knowledge.push(knowledgeUse({ suggestion, sceneId: shot.sceneId }, "TIMING_REFERENCE"));
          used.add(suggestion.id);
          if (used.size >= 2) break;
        }
      }
      timingByScene.set(shot.sceneId, used);
    }
    return { status: "VALIDATED" as const, plan: plan() as CinematicPlan, compiled, trace, motionSkills, inputHashes,
      initialRequests, usage: budget.usage(), timingMs, knowledge: summarizeKnowledge(knowledge) };
  } catch (error) {
    signal.throwIfAborted();
    return { status: "NEEDS_REPAIR" as const, reason: error instanceof Error ? error.message : "Composición inválida",
      trace, inputHashes, usage: budget.usage() };
  }
}
