import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { ProductionBrief, ResourceManifest } from "@apve/contracts";

type Entry = { id: string; scope: "creative" | "development"; activation: string[] };
const directory = new URL("../../../skills/", import.meta.url);

function isEntry(value: unknown): value is Entry {
  if (typeof value !== "object" || value === null) return false;
  const row = value as Record<string, unknown>;
  return typeof row.id === "string" && /^[a-z][a-z0-9-]{1,48}$/.test(row.id)
    && (row.scope === "creative" || row.scope === "development")
    && Array.isArray(row.activation) && row.activation.every((term) => typeof term === "string");
}

export async function stageCreativeSkills(workspace: string, brief: ProductionBrief, catalog: ResourceManifest[], visualOnly=false) {
  const entries: unknown = JSON.parse(await readFile(new URL("index.json", directory), "utf8"));
  if (!Array.isArray(entries) || !entries.every(isEntry)) throw new Error("Registro de skills inválido");
  const use = new Set(["plan", "repair"]);
  if (!visualOnly && (brief.mode === "AUTOMATIC" || brief.mode === "ASSISTED")) use.add("automatic");
  if (brief.datasets?.length) use.add("dataset");
  if (catalog.some((resource) => resource.capabilities.includes("world"))) use.add("three-d");
  if (catalog.some((resource) => resource.capabilities.includes("character"))) use.add("character");

  let bytes = 0;
  for (const entry of entries) {
    if (entry.scope !== "creative" || !entry.activation.some((tag) => use.has(tag))) continue;
    const source = await readFile(new URL(`${entry.id}/SKILL.md`, directory));
    if (source.byteLength > 8_192) throw new Error("Skill fuera del límite creativo");
    const destination = join(workspace, ".agents", "skills", entry.id);
    await mkdir(destination, { recursive: true });
    await writeFile(join(destination, "SKILL.md"), source, { flag: "wx" });
    bytes += source.byteLength;
  }
  return bytes;
}
