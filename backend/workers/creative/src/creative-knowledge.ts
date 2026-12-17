import {
  assertContractDefinition, normalizeTypologies, type CinematicSceneRequirement, type CinematicShot, type CreativeScene,
  type KnowledgeSuggestion, type KnowledgeUse, type ResourceManifest, type StoryBeat,
} from "@apve/contracts";

export type ScopedKnowledge = { suggestion: KnowledgeSuggestion; sceneId?: string };

export function readKnowledge(value: unknown): KnowledgeSuggestion[] {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 144) throw new Error("Proyección de conocimiento inválida");
  return value.map((entry: unknown) => {
    assertContractDefinition("creative-knowledge", "KnowledgeSuggestion", entry);
    return entry as KnowledgeSuggestion;
  });
}

export function selectKnowledge(values: readonly KnowledgeSuggestion[], scope: {
  stage: KnowledgeUse["stage"];
  typologies: readonly string[];
  capabilities?: readonly string[];
  beats?: readonly StoryBeat["purpose"][];
  resources?: readonly ResourceManifest[];
  theme?: string;
}) {
  const resources = new Map(scope.resources?.map((item) => [`${item.id}@${item.version}`, item]));
  const theme = scope.theme?.trim().toLowerCase();
  const selected = new Set(normalizeTypologies(scope.typologies));
  return values.filter(({ fragment, dependencies }) => fragment.stage === scope.stage
    && normalizeTypologies(fragment.typologies).some((type) => selected.has(type))
    && (scope.capabilities === undefined || fragment.capabilities.every((capability) => scope.capabilities!.includes(capability)))
    && (!scope.beats?.length || !fragment.beats.length || fragment.beats.some((beat) => scope.beats!.includes(beat)))
    && (!fragment.parameters.theme || !theme || fragment.parameters.theme === theme)
    && dependencies.every(({ resource, contentHash, licenseRef }) => {
      const current = resources.get(`${resource.componentId}@${resource.version}`);
      return current?.status === "APPROVED" && current.validationStatus === "PASSED"
        && current.contentHash === contentHash && current.licenseRef === licenseRef;
    }))
    .map((item) => ({ item, rank: item.fragment.capabilities.length * 2
      + item.fragment.beats.filter((beat) => scope.beats?.includes(beat)).length
      + (theme && item.fragment.parameters.theme === theme ? 2 : 0) }))
    .sort((a, b) => b.rank - a.rank || b.item.version - a.item.version || a.item.id.localeCompare(b.item.id))
    .slice(0, 2).map(({ item }) => item);
}

export function knowledgeUse({ suggestion, sceneId }: ScopedKnowledge, reason: KnowledgeUse["reason"]): KnowledgeUse {
  return { id: suggestion.id, version: suggestion.version, contentHash: suggestion.contentHash,
    sourceProductionId: suggestion.sourceProductionId, sourcePlanVersion: suggestion.sourcePlanVersion,
    stage: suggestion.fragment.stage, reason, ...(sceneId ? { sceneId } : {}) };
}

export function summarizeKnowledge(uses: readonly KnowledgeUse[]) {
  return [...new Map(uses.map((use) => [JSON.stringify([use.id, use.version, use.stage, use.sceneId, use.reason]), use])).values()];
}

export function titleRecipe(suggestion: KnowledgeSuggestion, scene: CinematicSceneRequirement, current: CreativeScene, text: string) {
  const [shot] = scene.shots;
  const [slot] = shot?.slots ?? [];
  const component = suggestion.dependencies.find(({ resource }) => resource.componentId === "typography.animated-title");
  const { parameters } = suggestion.fragment;
  if (suggestion.fragment.category !== "SCENE_RECIPE" || parameters.cue !== "TITLE_FROM_BRIEF"
    || parameters.shotCount !== 1 || parameters.layerCount !== 1
    || !shot || !slot || !component || scene.shots.length !== 1 || shot.slots.length !== 1
    || slot.actions.length || slot.entityId || slot.capabilities.length !== 1 || slot.capabilities[0] !== "title"
    || !["presentar el tema", "introduce the topic"].includes(slot.purpose.trim().toLowerCase())
    || !["encuadre frontal", "front", "frontal"].includes(shot.framing.trim().toLowerCase())
    || shot.lighting || scene.constraints.length || current.datasetIds?.length || current.anchors?.length
    || current.camera || current.transition || current.environment || current.template
    || current.intent?.constraints?.length || current.intent?.pendingDecisions?.length || current.intent?.camera?.length
    || current.intent?.lighting?.length || current.intent?.metaphors?.length || current.intent?.interactions?.length
    || !text.trim() || text.length > 118) return;
  const pose = { x: 0.5, y: 0.5, scale: 1, opacity: 1 };
  const materialized: CinematicShot = { id: shot.id, sceneId: scene.sceneId, directionId: scene.directionId,
    beatIds: shot.beatIds, layers: [{ slotId: slot.id, resource: component.resource, props: { text }, initial: pose, final: pose }], actions: [] };
  return { sceneId: scene.sceneId, shots: [materialized], knowledgeRecipe: knowledgeUse({ suggestion, sceneId: scene.sceneId }, "LOCAL_RECIPE") };
}
