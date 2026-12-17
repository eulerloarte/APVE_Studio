import { describe, expect, it } from "vitest";
import { parseContract } from "@apve/contracts";
import { compilePlan, contentHash } from "@apve/scene-compiler";
import { runCinematicComposition } from "../src/cinematic-composition.js";
import { cinematicOutput } from "../src/structured.js";
import { brief, cinematicFixture, measuredCinematicFixture } from "./cinematic-fixtures.js";

function expectValidated(result: Awaited<ReturnType<typeof runCinematicComposition>>) {
  if (result.status !== "VALIDATED") throw new Error(JSON.stringify(result));
  return result;
}

describe("CP-03 Global-to-Local", { timeout: 30000 }, () => {
  it("preserves validated inputs, persists character identity and routes four shots in one batch", async () => {
    const fixture = cinematicFixture();
    const result = expectValidated(await runCinematicComposition(fixture));
    expect(result.inputHashes.narrative).toBe(contentHash(fixture.locked));
    expect(result.plan.assignments.map(({ strategy }) => strategy)).toEqual(["B", "A", "B", "B"]);
    expect(fixture.calls[0]?.stage).toBe("direction");
    expect(fixture.calls.find(({ ids }) => ids.includes("exchange-1"))?.ids).toEqual([
      "exchange-1", "exchange-2", "exchange-3", "exchange-4",
    ]);
    expect(fixture.calls.some(({ ids }) => ids.includes("code-1"))).toBe(false);
    expect(result.plan.shots.filter(({ sceneId }) => sceneId === "exchange").flatMap(({ layers }) =>
      layers.filter(({ slotId }) => slotId === "ada").map(({ props }) => props.name))).toEqual(["Ada", "Ada", "Ada", "Ada"]);
    expect(result.plan.shots.every(({ sceneId, directionId }) => directionId === result.plan.direction.id
      && result.plan.direction.scenes.some((scene) => scene.sceneId === sceneId))).toBe(true);
    const actions = result.plan.shots.flatMap(({ actions }) => actions);
    expect(actions.some(({ action, withSlotId, beatId }) => action === "Point" && withSlotId === "noe"
      && result.plan.direction.beats.some((beat) => beat.beatId === beatId))).toBe(true);
    const motion = result.motionSkills.find(({ shotId }) => shotId === "exchange-1")?.manifest.map(({ id }) => id);
    const data = result.motionSkills.find(({ shotId }) => shotId === "results-1")?.manifest.map(({ id }) => id);
    expect(motion).toContain("character-animation");
    expect(motion).not.toContain("data-storytelling");
    expect(data).toContain("data-storytelling");
    expect(result.compiled.tracks[0]?.clips.filter(({ id }) => id.startsWith("exchange-")).map(({ startFrame }) => startFrame))
      .toEqual([0, 0, 0, 15, 15, 15, 30, 30, 30, 45, 45, 45]);
    expect(result.compiled.tracks[0]?.clips.find(({ id }) => id === "results-1:adoption")?.props?.source).toBe("CP-03 · fixture sintético");
  });

  it("exports a requested missing capability without inventing components or consuming local turns", async () => {
    const fixture = cinematicFixture();
    fixture.direction.scenes[0]!.shots[0]!.slots[0]!.capabilities = ["map-topology"];
    const result = await runCinematicComposition(fixture);
    if (result.status !== "BLOCKED_CAPABILITY") throw new Error(JSON.stringify(result));
    expect(result.requests[0]).toMatchObject({ status: "REQUESTED", sceneId: "exchange", capabilities: ["map-topology"] });
    expect(result.assignments[0]?.slots.find(({ shotId, slotId }) => shotId === "exchange-1" && slotId === "office")).toBeUndefined();
    expect(fixture.calls.map(({ stage }) => stage)).toEqual(["direction"]);
  });

  it("uses chronology and business comparisons on the same route", async () => {
    const fixture = cinematicFixture();
    fixture.direction.scenes[0]!.typologies = ["comparativa-negocios", "analisis-y-guia"];
    fixture.direction.scenes[2]!.typologies = ["historia-tecnologica"];
    fixture.direction.scenes[2]!.shots[0]!.slots[0]!.capabilities = ["timeline"];
    const timeline = fixture.proposals.find(({ id }) => id === "diagram-1")!.layers[0]!;
    timeline.resource = { componentId: "interface.timeline", version: "1.0.0" };
    timeline.props = { title: "Historia del prototipo", items: [{ label: "Prototipo" }, { label: "Validación" }, { label: "Adopción" }] };
    const result = expectValidated(await runCinematicComposition(fixture));
    expect(result.plan.shots.find(({ id }) => id === "diagram-1")?.layers[0]?.resource.componentId).toBe("interface.timeline");
    expect(result.plan.shots.find(({ id }) => id === "exchange-1")?.actions[0]).toMatchObject({ action: "Point", withSlotId: "noe" });
  });

  it("charges one redirection for an approved equivalent and preserves other scenes", async () => {
    const fixture = cinematicFixture();
    const before = structuredClone(fixture.direction);
    fixture.direction.scenes[0]!.shots[0]!.slots[0]!.capabilities = ["world", "office-archive"];
    const original = fixture.providers.CODEX_SDK.direction;
    fixture.providers.CODEX_SDK.direction = async (request, signal) => {
      const response = await original(request, signal);
      return request.repair ? { ...response, value: cinematicOutput.direction.encode(before) } : response;
    };
    const result = expectValidated(await runCinematicComposition({ ...fixture, equivalences: { "office-archive": ["office"] } }));
    expect(result.initialRequests).toHaveLength(1);
    expect(result.usage.repairs).toBe(1);
    expect(result.trace.filter(({ repair }) => repair)).toMatchObject([{ stage: "T04", reason: "missing-capability" }]);
    expect(result.plan.direction.scenes.slice(1)).toEqual(before.scenes.slice(1));
  });

  it("repairs invalid temporal intent only in the owning batch and leaves independent plans identical", async () => {
    const fixture = cinematicFixture();
    const baseline = expectValidated(await runCinematicComposition(fixture));
    fixture.calls.length = 0;
    const original = fixture.providers.CODEX_SDK.shots;
    fixture.providers.CODEX_SDK.shots = async (request, signal) => {
      const receipt = await original(request, signal);
      if (request.repair || !request.shotIds.includes("exchange-1")) return receipt;
      const candidate = cinematicOutput.shots.decode(receipt.value);
      candidate.shots[0]!.actions[0]!.at = { kind: "word", reference: "absent-word", relation: "ON_START" };
      return { ...receipt, value: cinematicOutput.shots.encode(candidate) };
    };
    const result = expectValidated(await runCinematicComposition(fixture));
    const repair = result.trace.filter(({ repair }) => repair);
    expect(repair).toMatchObject([{ stage: "T06", shotIds: ["exchange-1", "exchange-2", "exchange-3", "exchange-4"], reason: "invalid-timing" }]);
    expect(result.plan.shots.filter(({ sceneId }) => sceneId !== "exchange")).toEqual(baseline.plan.shots.filter(({ sceneId }) => sceneId !== "exchange"));
  });

  it("rejects absolute timestamps, unknown anchors and circular relations", async () => {
    const fixture = cinematicFixture();
    const baseline = expectValidated(await runCinematicComposition(fixture));
    const plan = structuredClone(baseline.plan);
    const anchor = plan.shots[0]!.actions[0]!;
    expect(() => parseContract("cinematic-plan", { ...plan, shots: [{ ...plan.shots[0], actions: [{ ...anchor, frame: 10 }] }] })).toThrow();
    anchor.at = { kind: "action", reference: anchor.id, relation: "AFTER" };
    expect(() => compilePlan(fixture.locked, { cinematic: plan, registry: fixture.registry })).toThrow(/cíclica/);
    anchor.at = { kind: "word", reference: "absent", relation: "ON_START" };
    expect(() => compilePlan(fixture.locked, { cinematic: plan, registry: fixture.registry })).toThrow(/alineación medida/);
  });

  it("resolves a word from measured audio and checks subtitles through the final spoken word", async () => {
    const fixture = cinematicFixture();
    const rendered = expectValidated(await runCinematicComposition(fixture));
    const { input, audio, cinematic } = measuredCinematicFixture(rendered.plan);
    const result = compilePlan(input, { cinematic, narration: audio, registry: fixture.registry });
    const anchor = result.tracks[0]?.clips.flatMap((clip) => clip.events ?? []).find(({ anchorId }) => anchorId === "reveal");
    const word = audio.alignment.words.find(({ wordId }) => wordId === "tecnologia-w5")!;
    expect(anchor?.frame).toBe(Math.floor(word.startUs! * 30 / 1_000_000));
    expect(result.tracks.some(({ kind }) => kind === "captions")).toBe(true);
    const incomplete = { ...audio, captions: { ...audio.captions, cues: audio.captions.cues.slice(0, 1) } };
    expect(() => compilePlan(input, { cinematic, narration: incomplete, registry: fixture.registry })).toThrow(/subtítulos/);
  });

  it.each(["MANUAL", "TEMPLATE"] as const)("bypasses %s before a provider turn", async (mode) => {
    const fixture = cinematicFixture();
    await expect(runCinematicComposition({ ...fixture, brief: { ...brief, mode } })).resolves.toEqual({ status: "bypassed" });
    expect(fixture.calls).toHaveLength(0);
  });
});
