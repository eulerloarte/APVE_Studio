import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const depcruise = fileURLToPath(
  new URL("../../node_modules/dependency-cruiser/bin/dependency-cruiser.mjs", import.meta.url),
);
const roots = ["backend/contracts", "backend/packages", "backend/workers", "frontend/src"];
const implementedRoots = roots.filter((directory) =>
  existsSync(new URL(`../../${directory}/`, import.meta.url)),
);

if (implementedRoots.length === 0) {
  console.log("dependency-cruiser: no TypeScript packages exist yet");
} else {
  const result = spawnSync(process.execPath, [depcruise, "--config", ".dependency-cruiser.cjs", ...implementedRoots], {
    cwd: root,
    stdio: "inherit",
  });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
}
