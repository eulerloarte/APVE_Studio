import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { compilePlan, contentHash } from "@apve/scene-compiler";
import { runControlledCinematic } from "../src/cinematic-composition.js";
import { cinematicFixture, measuredCinematicFixture } from "./cinematic-fixtures.js";

const out = process.argv[2];
if (!out) throw new Error("Indica el directorio de evidencia CP-03");
const fixture = cinematicFixture();
const run = () => runControlledCinematic({ brief: fixture.brief, narrativePlan: fixture.locked,
  creativeCatalog: fixture.catalog, creativeWorkUnit: fixture.work }, fixture);
const complete = await run();
if (complete.status !== "VALIDATED") throw new Error(JSON.stringify(complete));
fixture.direction.scenes[0]!.shots[0]!.slots[0]!.capabilities = ["map-topology"];
const blocked = await run();
if (blocked.status !== "BLOCKED_CAPABILITY") throw new Error(JSON.stringify(blocked));

const measured = measuredCinematicFixture(complete.plan);
const narratedDsl = compilePlan(measured.input, { cinematic: measured.cinematic, narration: measured.audio, registry: fixture.registry });

await mkdir(out, { recursive: true });
const files = {
  "narrative-input.json": fixture.locked,
  "global-visual-direction.json": complete.plan.direction,
  "scene-requirements.json": complete.plan.direction.scenes,
  "resource-assignment-plan.json": complete.plan.assignments,
  "scene-shot-plan.json": complete.plan.shots,
  "cinematic-plan.json": complete.plan,
  "synchronized-audiovisual-plan.dsl.json": complete.compiled,
  "measured-audio.dsl.json": narratedDsl,
  "measured-audio-reference.json": { alignment: measured.audio.alignment.id, media: measured.audio.manifest.voice,
    narrationInputHash: contentHash(measured.audio), anchor: narratedDsl.tracks[0]?.clips.flatMap(({ events }) => events ?? []).find(({ anchorId }) => anchorId === "reveal") },
  "selection-and-budget.json": { inputs: complete.inputHashes, model: "cp-03-simulated", batches: complete.trace,
    motionSkills: complete.motionSkills, usage: complete.usage },
  "blocked-capability.json": { status: blocked.status, requests: blocked.requests, usage: blocked.usage },
};
await Promise.all(Object.entries(files).map(([name, value]) => writeFile(join(out, name), `${JSON.stringify(value, null, 2)}\n`, { flag: "wx" })));
