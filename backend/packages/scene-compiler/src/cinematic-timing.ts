import type {
  CinematicPlan, CinematicPose, CompiledVideoDSL, CreativeScene, RegistrySnapshot, WordAlignment,
} from "@apve/contracts";
import { timeFrame } from "./timing.js";

type Clip = CompiledVideoDSL["tracks"][number]["clips"][number];
type Event = NonNullable<Clip["events"]>[number];
type Window = { start: number; end: number };

export class CinematicTimingError extends Error {
  constructor(readonly shotId: string, message: string) { super(message); }
}

export function cinematicCuts(plan: CinematicPlan, scene: CreativeScene, window: Window, registry: RegistrySnapshot,
  alignment: WordAlignment | undefined, shift: number) {
  const requirement = plan.direction.scenes.find(({ sceneId }) => sceneId === scene.id);
  const assignment = plan.assignments.find(({ sceneId }) => sceneId === scene.id);
  if (!requirement || !assignment || assignment.strategy === "C" || assignment.missing.length) {
    throw new CinematicTimingError(scene.id, "La escena tiene requisitos audiovisuales pendientes");
  }
  const cutById = new Map(plan.shots.filter(({ sceneId }) => sceneId === scene.id).map((shot) => [shot.id, shot]));
  if (cutById.size !== requirement.shots.length) throw new CinematicTimingError(scene.id, "Número de shots incorrecto");
  const total = requirement.shots.reduce((sum, shot) => sum + shot.weight, 0);
  let offset = 0;
  let start = window.start;
  const windows = new Map(requirement.shots.map((shot) => {
    offset += shot.weight;
    const end = window.start + Math.round((window.end - window.start) * offset / total);
    const current = { start, end };
    start = end;
    if (end <= current.start) throw new CinematicTimingError(shot.id, "Shot sin fotogramas disponibles");
    return [shot.id, current];
  }));
  const resources = new Map(registry.resources.map((row) => [`${row.resourceId}@${row.version}`, row.contentHash]));
  const { fps, safeInset } = plan.direction.format;
  const wordById = new Map(alignment?.words.map((word) => [word.wordId, word]));
  const segmentById = new Map(alignment?.segments.map((segment) => [segment.id, segment]));

  function pose(value: CinematicPose) {
    return { x: (value.x - 0.5) * 1080, y: (value.y - 0.5) * 1920, scale: value.scale, opacity: value.opacity };
  }

  return requirement.shots.map((spec) => {
    const shot = cutById.get(spec.id);
    const frames = windows.get(spec.id)!;
    const invalid = (reason: string): never => { throw new CinematicTimingError(spec.id, reason); };
    if (!shot || shot.directionId !== plan.direction.id || shot.beatIds.length !== spec.beatIds.length
      || shot.beatIds.some((beatId) => !spec.beatIds.includes(beatId))) {
      return invalid("El shot cambió la dirección o los StoryBeats");
    }
    const layers = new Map(shot.layers.map((layer) => [layer.slotId, layer]));
    const required = new Map(spec.slots.map((layer) => [layer.id, layer]));
    if (layers.size !== required.size || layers.size !== shot.layers.length) return invalid("Capas obligatorias incompletas");
    for (const layer of shot.layers) {
      const pinned = assignment.slots.find(({ shotId, slotId }) => shotId === shot.id && slotId === layer.slotId);
      const key = `${layer.resource.componentId}@${layer.resource.version}`;
      if (!required.has(layer.slotId) || !pinned || pinned.resource.componentId !== layer.resource.componentId
        || pinned.resource.version !== layer.resource.version || resources.get(key) !== pinned.contentHash
        || pinned.dependencyRefs.some(({ resource, contentHash }) => resources.get(`${resource.componentId}@${resource.version}`) !== contentHash)) {
        return invalid("Capa o dependencia ajena al snapshot de asignaciones");
      }
      if ([layer.initial.x, layer.initial.y, layer.final.x, layer.final.y].some((point) => point < safeInset || point > 1 - safeInset)) {
        return invalid("Posición declarada fuera de la zona segura");
      }
    }
    const actions = new Map(shot.actions.map((action) => [action.id, action]));
    if (actions.size !== shot.actions.length) return invalid("Acción duplicada");
    const resolved = new Map<string, number>();
    const visiting = new Set<string>();

    function resolve(id: string): number {
      const prior = resolved.get(id);
      if (prior !== undefined) return prior;
      const action = actions.get(id);
      if (!action || visiting.has(id)) return invalid("Acción desconocida o dependencia temporal cíclica");
      if (!layers.has(action.slotId) || (action.withSlotId && (action.withSlotId === action.slotId || !layers.has(action.withSlotId)))
        || !spec.beatIds.includes(action.beatId)) return invalid("Acción sin capa, interlocutor o StoryBeat válido");
      visiting.add(id);
      const { kind, relation, progress, reference } = action.at;
      let first: number;
      let last: number;
      if (kind === "relative") {
        if (reference !== undefined || progress === undefined) return invalid("Se esperaba una posición relativa sin identificador externo");
        first = last = frames.start + Math.round((frames.end - frames.start - 1) * progress);
      } else {
        if (!reference || progress !== undefined) return invalid("Se esperaba una referencia simbólica");
        if (kind === "action") first = last = resolve(reference);
        else if (kind === "beat") {
          const takes = requirement!.shots.filter((take) => take.beatIds.includes(reference));
          if (!takes.length) return invalid("StoryBeat sin intervalo en la escena");
          first = windows.get(takes[0]!.id)!.start;
          last = windows.get(takes.at(-1)!.id)!.end - 1;
        } else {
          const word = kind === "word" ? wordById.get(reference) : undefined;
          const segment = kind === "segment" ? segmentById.get(reference) : undefined;
          const anchor = word ?? segment;
          const sceneId = word?.segmentId ?? segment?.id;
          if (!anchor || sceneId !== scene.id || anchor.startUs === null || anchor.endUs === null
            || (word && word.status !== "aligned")) return invalid("Word ID o Segment ID sin alineación medida en la escena");
          first = timeFrame(anchor.startUs, fps, "floor") + shift;
          last = Math.max(first, timeFrame(anchor.endUs, fps, "ceil") + shift - 1);
        }
      }
      const frame = relation === "BEFORE" ? first - 1 : relation === "AFTER" ? last + 1 : relation === "ON_START" ? first : last;
      if (frame < frames.start || frame >= frames.end) return invalid(`Ancla fuera del shot: ${id}`);
      visiting.delete(id);
      resolved.set(id, frame);
      return frame;
    }

    for (const slot of spec.slots) {
      if (slot.actions.some((id) => !shot.actions.some((item) => item.slotId === slot.id && item.event === "action" && item.action === id))) {
        return invalid(`Acción obligatoria sin trazabilidad: ${slot.id}`);
      }
    }
    if (!shot.layers.some((layer) => layer.initial.opacity > 0 && layer.final.opacity > 0
      && !shot.actions.some((action) => action.slotId === layer.slotId && action.event === "show" && resolve(action.id) > frames.start))) {
      return invalid("El plano deja un hueco visual sin cobertura estable");
    }
    const events = shot.actions.map<Event>((action) => {
      if ((action.event === "action") !== (action.action !== undefined) || (action.event === "camera") !== (action.preset !== undefined)) {
        return invalid("La acción declarativa no coincide con su evento");
      }
      return { frame: resolve(action.id), target: action.slotId, event: action.event, anchorId: action.id,
        source: action.at.kind === "word" ? "word" : "segment",
        ...(action.action ? { parameters: { action: action.action, ...(action.withSlotId ? { interlocutor: action.withSlotId } : {}) } } : {}),
        ...(action.preset ? { parameters: { preset: action.preset } } : {}) };
    });
    const transitions = shot.transition ? Math.min(frames.end - frames.start - 1, Math.round((frames.end - frames.start) * shot.transition.fraction)) : 0;
    const selections = shot.layers.map(({ resource, slotId, props }) => ({ ...resource, id: slotId, props }));
    const motion = shot.layers.map((layer) => {
      const initial = pose(layer.initial);
      const final = pose(layer.final);
      const endFrame = frames.end - frames.start - 1;
      const properties = ["x", "y", "scale", "opacity"] as const;
      return { transform: initial, keyframes: endFrame > 0 ? properties.flatMap((property) => initial[property] === final[property] ? [] : [
        { frame: 0, property, value: initial[property] },
        { frame: endFrame, property, value: final[property], ...(layer.easing ? { easing: layer.easing } : {}) },
      ]) : [] };
    });
    return { id: shot.id, ...frames, selections, events, motion, camera: shot.camera,
      transition: shot.transition && transitions > 0 ? { kind: shot.transition.kind, durationInFrames: transitions } : undefined };
  });
}
