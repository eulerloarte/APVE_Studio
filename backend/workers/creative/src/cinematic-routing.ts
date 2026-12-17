import { createHash } from "node:crypto";
import {
  parseContract, type AssetRequest, type CinematicResourceAssignment, type CinematicShot,
  type ComponentReference, type GlobalVisualDirection, type KnowledgeUse, type ResourceManifest, type SceneRequirement,
} from "@apve/contracts";

export type SlotQuery = { key: string; requirement: SceneRequirement; capabilities: readonly string[] };
export type CinematicRouter = (queries: readonly SlotQuery[]) => Promise<Readonly<Record<string, readonly ComponentReference[]>>>;

/** Materialized by Registry from an approved template revision. It is a candidate, not a new catalog entry. */
export type SceneRecipe = { sceneId: string; shots: readonly CinematicShot[] } & (
  { template: ComponentReference; knowledgeRecipe?: never } | { knowledgeRecipe: KnowledgeUse; template?: never });
export const resourceKey = ({ componentId, version }: ComponentReference) => `${componentId}@${version}`;
export const slotKey = (shotId: string, slotId: string) => JSON.stringify([shotId, slotId]);

const cost = { LOW: 0, MEDIUM: 1, HIGH: 2 } as const;

export async function routeCinematicResources(options: {
  productionId: string;
  direction: GlobalVisualDirection;
  catalog: readonly ResourceManifest[];
  recipes: readonly SceneRecipe[];
  durations: ReadonlyMap<string, number>;
  router: CinematicRouter;
}) {
  const { direction, catalog, recipes, router, durations, productionId } = options;
  const registry = new Map(catalog.map((resource) => [`${resource.id}@${resource.version}`, resource]));
  if (registry.size !== catalog.length) throw new Error("El catálogo contiene versiones duplicadas");
  const queries = direction.scenes.flatMap((scene) => scene.shots.flatMap((shot) =>
    shot.slots.map<SlotQuery>((slot) => ({
      key: slotKey(shot.id, slot.id), capabilities: slot.capabilities,
      requirement: {
        schemaVersion: "1.0.0", id: shot.id, narrativePurpose: slot.purpose,
        concepts: slot.capabilities, requiredActions: slot.actions,
        targetDurationSeconds: durations.get(scene.sceneId) ?? 0,
        ...(scene.theme ? { theme: scene.theme } : {}),
        ...(scene.maxRenderCost ? { renderCostLimit: scene.maxRenderCost } : {}),
      },
    })),
  ));
  const ranked = await router(queries);
  const fixedEntities = new Map<string, ComponentReference>();
  const materialized: CinematicShot[] = [];
  const assignments: CinematicResourceAssignment[] = [];

  function dependencies(resource: ComponentReference, path: readonly string[] = []) {
    const key = resourceKey(resource);
    const found = registry.get(key);
    if (!found || found.status !== "APPROVED" || found.validationStatus !== "PASSED" || found.licenseRef !== "APVE-ORIGINAL"
      || path.includes(key)) throw new Error(`Dependencia de recurso indisponible: ${key}`);
    const results: CinematicResourceAssignment["slots"][number]["dependencyRefs"] = [];
    for (const child of found.dependencies) {
      const nested = dependencies(child, [...path, key]);
      results.push({ resource: child, contentHash: registry.get(resourceKey(child))!.contentHash }, ...nested);
    }
    return [...new Map(results.map((item) => [resourceKey(item.resource), item])).values()];
  }

  for (const scene of direction.scenes) {
    const sceneSlots = scene.shots.flatMap((shot) => shot.slots.map((slot) => ({ shot, slot })));
    const recipe = recipes.find((entry) => {
      if (entry.sceneId !== scene.sceneId || entry.shots.length !== scene.shots.length) return false;
      if (entry.template) {
        const approved = registry.get(resourceKey(entry.template));
        if (approved?.kind !== "TEMPLATE" || approved.status !== "APPROVED" || approved.validationStatus !== "PASSED"
          || approved.licenseRef !== "APVE-ORIGINAL" || cost[approved.renderCostClass] > cost[scene.maxRenderCost ?? "HIGH"]
          || (scene.theme && !approved.supportedThemes.includes(scene.theme))) return false;
        dependencies(entry.template);
      }
      return entry.shots.every((shot, index) => {
        const required = scene.shots[index];
        return required?.id === shot.id && shot.sceneId === scene.sceneId && shot.directionId === direction.id
          && shot.layers.length === required.slots.length && required.slots.every((slot) => {
            const layer = shot.layers.find(({ slotId }) => slotId === slot.id);
            const fixed = slot.entityId ? fixedEntities.get(slot.entityId) : undefined;
            return !!layer && (!fixed || resourceKey(layer.resource) === resourceKey(fixed))
              && ranked[slotKey(shot.id, slot.id)]?.some((resource) => resourceKey(resource) === resourceKey(layer.resource))
              && slot.actions.every((id) => shot.actions.some((action) => action.slotId === slot.id && action.action === id));
          });
      });
    });
    const staged = new Map(fixedEntities);
    const missing = new Set<string>();
    const slots: CinematicResourceAssignment["slots"] = [];
    for (const { shot, slot } of sceneSlots) {
      const pinned = slot.entityId ? staged.get(slot.entityId) : undefined;
      const candidates = ranked[slotKey(shot.id, slot.id)] ?? [];
      const desired = recipe?.shots.find(({ id }) => id === shot.id)?.layers.find(({ slotId }) => slotId === slot.id)?.resource;
      const reference = candidates.find((item) => (!pinned || resourceKey(item) === resourceKey(pinned))
        && (!desired || resourceKey(item) === resourceKey(desired)));
      if (!reference) {
        for (const value of [...slot.capabilities, ...slot.actions]) missing.add(value);
        continue;
      }
      const manifest = registry.get(resourceKey(reference));
      if (!manifest || !slot.capabilities.every((item) => manifest.capabilities.includes(item))
        || !slot.actions.every((item) => manifest.supportedActions.includes(item))) throw new Error("El router devolvió un candidato incompatible");
      const dependencyRefs = dependencies(reference);
      slots.push({ shotId: shot.id, slotId: slot.id, resource: reference, contentHash: manifest.contentHash, dependencyRefs });
      if (slot.entityId) staged.set(slot.entityId, reference);
    }
    if (missing.size) {
      const uncovered = [...missing].sort();
      const capabilities = [...new Set(sceneSlots.flatMap(({ slot }) => slot.capabilities))].filter((key) => missing.has(key));
      const actions = [...new Set(sceneSlots.flatMap(({ slot }) => slot.actions))].filter((key) => missing.has(key));
      const request: AssetRequest = parseContract("asset-request", {
        schemaVersion: "1.0.0", id: `cinema-${createHash("sha256").update(JSON.stringify([productionId, scene.sceneId])).digest("hex").slice(0, 24)}`,
        productionId, sceneId: scene.sceneId,
        narrativeNeed: `Cubrir requisitos visuales validados de la escena ${scene.sceneId}`,
        justification: `Sin candidato compatible: ${uncovered.join(", ")}`, alternatives: [],
        propsSchema: { type: "object", additionalProperties: false }, capabilities, actions,
        technicalConstraints: scene.constraints,
        budget: { maxCalls: 0, maxRepairs: 0, targetTokens: 0, maxCandidates: 0,
          maxContextTokens: 0, maxSeconds: 1, maxConcurrency: 1, allowAssetExtension: false },
        acceptanceCriteria: uncovered.map((id) => `Verificar cobertura declarativa de ${id}`), status: "REQUESTED",
      });
      assignments.push({ sceneId: scene.sceneId, strategy: "C", slots, missing: uncovered, request });
      continue;
    }
    for (const [id, reference] of staged) fixedEntities.set(id, reference);
    if (recipe) materialized.push(...recipe.shots);
    assignments.push({ sceneId: scene.sceneId, strategy: recipe ? "A" : "B", slots, missing: [],
      ...(recipe?.template ? { recipe: recipe.template } : recipe ? { knowledgeRecipe: recipe.knowledgeRecipe } : {}) });
  }
  return { assignments, materialized };
}
