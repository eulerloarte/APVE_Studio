import { readFile, writeFile } from "node:fs/promises";
import { listDefinitions } from "../packages/component-registry/src/catalog.js";
import { snapshotBuiltins } from "../packages/scene-compiler/src/index.js";

const snapshot = snapshotBuiltins();
const hashes = new Map(snapshotBuiltins(true).resources.map((resource) => [resource.resourceId, resource.contentHash]));
const definitions = listDefinitions();
const ordered = definitions.map((definition) => {
  const contentHash = hashes.get(definition.id);
  if (!contentHash) throw new Error(`No hay huella para ${definition.id}`);
  return {
    schemaVersion: "1.0.0",
    id: definition.id,
    version: definition.version,
    kind: "COMPONENT",
    status: "APPROVED",
    description: definition.label,
    tags: [...new Set([definition.family, definition.variant])],
    capabilities: [...new Set([definition.family, definition.variant, definition.placement])],
    supportedActions: definition.actions,
    supportedThemes: ["apve-dark"],
    propsSchema: definition.schema,
    dependencies: [],
    licenseRef: "APVE-ORIGINAL",
    sourceAttribution: { name: "APVE Generator" },
    contentHash,
    renderCostClass: definition.family === "world" ? "HIGH" : "LOW",
    validationStatus: "PASSED",
    compatibility: { minEngineVersion: "1.0.0" },
  };
}).sort((left, right) => left.id < right.id ? -1 : left.id > right.id ? 1 : 0);

const generated = new URL("../src/apve/modules/registry/builtin_resources.json", import.meta.url);
const staged = new Set(definitions.filter((definition)=>definition.review).map((definition)=>definition.id));
const resources = ordered.filter((resource)=>!staged.has(resource.id));
const candidates = ordered.filter((resource)=>staged.has(resource.id));
const serialized = `${JSON.stringify({ snapshot, resources, candidates }, null, 2)}\n`;

if (process.argv.includes("--check")) {
  if ((await readFile(generated, "utf8")).replaceAll("\r\n", "\n") !== serialized) {
    throw new Error("El catálogo persistente no coincide con el registro ejecutable");
  }
} else {
  await writeFile(generated, serialized, "utf8");
}
