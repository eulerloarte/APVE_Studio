import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { normalizeTypologies, typologies, type CreativeSkillReference, type CreativeStage, type StoredTypology } from "@apve/contracts";
export type SkillRequest = {
  stage: CreativeStage;
  typologies: readonly StoredTypology[];
  capabilities: readonly string[];
  decisions: readonly string[];
};
type SkillEntry = {
  id: string;
  version: string;
  scope: "creative" | "development";
  description: string;
  context: {
    tasks: string[];
    primaryTasks: string[];
    typologies: string[];
    capabilities: string[];
    decisions: string[];
    dependencies: string[];
    references: string[];
    mandatoryInstructions: "SKILL.md";
    estimatedTokens: number;
  };
};

const directory = new URL("../../../skills/", import.meta.url);

export async function loadSkillRegistry() {
  const entries = JSON.parse(await readFile(new URL("index.json", directory), "utf8")) as SkillEntry[];
  const registry = new Map(entries.map((entry) => [entry.id, entry]));
  const validTypologies = new Set<string>(["*", ...typologies]);
  if (registry.size !== entries.length || entries.some((entry) =>
    !/^[a-z][a-z0-9-]{1,48}$/.test(entry.id) || !/^\d+\.\d+\.\d+$/.test(entry.version)
    || !entry.description || entry.context.mandatoryInstructions !== "SKILL.md"
    || !Number.isInteger(entry.context.estimatedTokens) || entry.context.estimatedTokens < 1
    || entry.context.typologies.some((type) => !validTypologies.has(type))
    || entry.context.dependencies.some((id) => !registry.has(id))
    || entry.context.primaryTasks.some((task) => !entry.context.tasks.includes(task)))) {
    throw new Error("Registro contextual de skills inválido");
  }
  return registry;
}

type Selection = { entry: SkillEntry; role: "primary" | "complement" | "dependency"; reasons: string[] };

export async function resolveSkills(registry: Awaited<ReturnType<typeof loadSkillRegistry>>, request: SkillRequest) {
  const selection = new Map<string, Selection>();
  const exclusions = new Map<string, string>();
  const matches: { entry: SkillEntry; reasons: string[] }[] = [];
  const requested = new Set<string>(normalizeTypologies(request.typologies));
  for (const entry of registry.values()) {
    const context = entry.context;
    const preferred = context.primaryTasks.includes(request.stage);
    const matchingType = context.typologies.some((type) => requested.has(type));
    const matchingCapabilities = context.capabilities.filter((item) => request.capabilities.includes(item));
    const matchingDecisions = context.decisions.filter((item) => request.decisions.includes(item));
    const matchingSignal = matchingType || matchingCapabilities.length > 0 || matchingDecisions.length > 0;
    const general = context.typologies.includes("*") && !context.capabilities.length && !context.decisions.length;
    if (entry.scope !== "creative") exclusions.set(entry.id, "development-only");
    else if (!context.tasks.includes(request.stage)) exclusions.set(entry.id, "different-task");
    else if (!preferred && !general && !matchingSignal) exclusions.set(entry.id, "no-effective-need");
    else matches.push({ entry, reasons: [
      ...(preferred ? ["stage-primary"] : []), ...(general ? ["shared-task"] : []),
      ...(matchingType ? ["matching-typology"] : []),
      ...matchingCapabilities.map((item) => `capability:${item}`),
      ...matchingDecisions.map((item) => `decision:${item}`),
    ] });
  }
  const primary = matches.find(({ entry }) => entry.context.primaryTasks.includes(request.stage)) ?? matches[0];
  for (const match of matches) selection.set(match.entry.id, { ...match, role: match === primary ? "primary" : "complement" });

  const visiting = new Set<string>();
  const resolved = new Set<string>();
  function visit(entry: SkillEntry) {
    if (resolved.has(entry.id)) return;
    if (visiting.has(entry.id)) throw new Error("Dependencia cíclica de skill");
    visiting.add(entry.id);
    for (const id of entry.context.dependencies) {
      const dependency = registry.get(id);
      if (dependency?.scope !== "creative") throw new Error("Dependencia creativa no autorizada");
      const selected = selection.get(id);
      const reason = `required-by:${entry.id}`;
      if (selected) selected.reasons.push(reason);
      else selection.set(id, { entry: dependency, role: "dependency", reasons: [reason] });
      exclusions.delete(id);
      visit(dependency);
    }
    visiting.delete(entry.id);
    resolved.add(entry.id);
  }
  for (const { entry } of selection.values()) visit(entry);

  const included = await Promise.all([...selection.values()].sort((a, b) =>
    Number(b.role === "primary") - Number(a.role === "primary") || a.entry.id.localeCompare(b.entry.id, "en"),
  ).map(async ({ entry, role, reasons }) => {
    const content = await readFile(new URL(`${entry.id}/${entry.context.mandatoryInstructions}`, directory));
    const instructions = content.toString("utf8");
    const portable = instructions.replace(/\r\n/g, "\n");
    const estimates = [portable, portable.replace(/\n/g, "\r\n")].map((value) => Math.ceil(Buffer.byteLength(value) / 3));
    if (content.length > 8192 || !estimates.includes(entry.context.estimatedTokens)) {
      throw new Error(`Tamaño de contexto fuera del registro: ${entry.id}`);
    }
    const reference: CreativeSkillReference = { id: entry.id, version: entry.version,
      contentHash: createHash("sha256").update(content).digest("hex") };
    return { reference, role, reasons, instructions, dependencies: entry.context.dependencies,
      references: entry.context.references, estimatedTokens: Math.ceil(content.length / 3) };
  }));
  return { included, excluded: [...exclusions].map(([id, reason]) => ({id, reason,
    version: registry.get(id)!.version, dependencies: registry.get(id)!.context.dependencies })) };
}
