import { readFileSync } from "node:fs";
import { parseContract, type CinematicShot, type GlobalVisualDirection } from "@apve/contracts";
import type { WorkInput } from "@apve/messaging";
import { compilePlan, snapshotBuiltins } from "@apve/scene-compiler";
import { cinematicReceipt, resynchronizeControlled, runControlledCinematic } from "../src/cinematic-composition.js";
import { cinematicOutput } from "../src/structured.js";
import { builtinRouter } from "./cinematic-fixtures.js";
import { simulatedCinematicBudget } from "./controlled-context.js";

const { input, damageSync } = JSON.parse(readFileSync(0, "utf8")) as {
  input: WorkInput; damageSync?: boolean;
};

if (input.stage === "COMPILING") {
  const registry = parseContract("registry-snapshot", input.registrySnapshot);
  process.stdout.write(JSON.stringify({ filename: "compiled.json", value: compilePlan(input.plan, { registry }) }));
} else {
  const unit = parseContract("creative-work-unit", input.creativeWorkUnit);
  if (unit.stage === "T07") {
    process.stdout.write(JSON.stringify({ filename: "synchronized.json", value: resynchronizeControlled(input) }));
  } else {
    const locked = parseContract("creative-plan", input.narrativePlan);
    const brief = parseContract("production-brief", input.brief);
    const layout = locked.narrativeLayout!;
    const catalog = (input.creativeCatalog as unknown[]).map((item) => parseContract("resource-manifest", item));
    const title = catalog.find((item) => item.id === "typography.animated-title");
    if (!title) throw new Error("La tipografía del fixture debe estar entre los candidatos aprobados");
    const format = { width: 1080, height: 1920, fps: 30, safeInset: 0.12 };
    const direction: GlobalVisualDirection = {
      id: "cp04-direction", style: "Editorial", rhythm: "Pausa controlada", format, constraints: brief.constraints ?? [],
      beats: layout.storyBeats.map((beat) => ({ beatId: beat.id, visualEvent: beat.narrativePurpose, claimIds: [] })),
      entities: [],
      scenes: locked.scenes.map((scene, index) => ({
        sceneId: scene.id, directionId: "cp04-direction", beatIds: scene.narrativeTrace!.storyBeatIds,
        requirementIds: scene.narrativeTrace!.requirementIds, typologies: ["analisis-y-guia"], continuity: "editorial",
        ...(index ? { previousSceneId: locked.scenes[index - 1]!.id } : {}),
        ...(index + 1 < locked.scenes.length ? { nextSceneId: locked.scenes[index + 1]!.id } : {}),
        constraints: brief.constraints ?? [],
        shots: [{ id: scene.id + "-main", weight: 1, framing: "Encuadre frontal",
          beatIds: scene.narrativeTrace!.storyBeatIds,
          slots: [{ id: "title", capabilities: ["title"], actions: [], purpose: "Presentar el tema",
            textRationale: "El título identifica el tema sobre el fondo de la escena." }] }],
      })),
    };
    const shots: CinematicShot[] = direction.scenes.map((scene) => ({
      id: scene.shots[0]!.id, sceneId: scene.sceneId, directionId: direction.id, beatIds: scene.beatIds, actions: [],
      layers: [{ slotId: "title", resource: { componentId: title.id, version: title.version }, props: { text: brief.topic },
        initial: { x: 0.5, y: 0.5, scale: 1, opacity: 1 }, final: { x: 0.5, y: 0.5, scale: 1, opacity: 1 } }],
    }));
    const asTurn = (value: unknown) => ({ value, usage: null, sessionId: null, model: "cp-04-simulated" });
    const result = await runControlledCinematic(input, {
      claims: [], format, registry: snapshotBuiltins(), router: builtinRouter(catalog), signal: new AbortController().signal,
      budgetFor: simulatedCinematicBudget,
      providers: { CODEX_SDK: {
        async direction() { return asTurn(cinematicOutput.direction.encode(direction)); },
        async shots({ shotIds }) { return asTurn(cinematicOutput.shots.encode({ shots: shots.filter((shot) => shotIds.includes(shot.id)) })); },
      } },
    });
    if (result.status !== "VALIDATED") throw new Error(JSON.stringify(result));
    const { handoff, receipt } = cinematicReceipt(unit, result, "cp-04-simulated");
    if (damageSync) handoff.synchronized.tracks[0]!.clips[0]!.startFrame += 1;
    process.stdout.write(JSON.stringify({ filename: "cinematic.json", value: handoff, receipt }));
  }
}
