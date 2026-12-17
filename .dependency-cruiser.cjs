const { existsSync } = require("node:fs");

const frontendLayers = ["app", "widgets", "features", "entities", "shared"];
const browserPackages = [
  "audio-composition",
  "characters",
  "component-registry",
  "data-visualization",
  "motion",
  "scene-compiler",
  "templates",
  "themes",
  "typography",
  "video-compositions",
  "video-dsl",
  "visual-2d",
  "visual-3d",
].join("|");
const browserSources = `^(frontend/src/|backend/contracts/|backend/packages/(${browserPackages})/)`;

module.exports = {
  forbidden: [
    {
      name: "no-cycles",
      severity: "error",
      from: {},
      to: { circular: true },
    },
    {
      name: "browser-code-cannot-import-workers-or-servers",
      severity: "error",
      from: { path: browserSources },
      to: {
        path: "^(backend/(src|workers|packages)/)|(@openai[/+]codex-sdk[/.@]|@remotion[/+](renderer|bundler)[/.@]|(?:^|/)amqplib[/.@])",
        pathNot: `^backend/packages/(${browserPackages})/`,
      },
    },
    {
      name: "browser-code-cannot-import-node-builtins",
      severity: "error",
      from: { path: browserSources, pathNot: "(^backend/contracts/.*\\.test\\.|[/]tests?[/])" },
      to: { dependencyTypes: ["core"] },
    },
    {
      name: "workspace-imports-use-package-specifiers",
      severity: "error",
      from: { path: "^((?:backend/(?:packages|workers)/[^/]+|backend/contracts|frontend))/" },
      to: {
        path: "^(?:backend/(?:packages|workers|contracts)/|frontend/)",
        pathNot: "^$1/",
        dependencyTypes: ["local"],
      },
    },
    ...frontendLayers.slice(1).map((layer, index) => ({
      name: `frontend-${layer}-depends-on-lower-layers`,
      severity: "error",
      from: { path: `^frontend/src/${layer}/` },
      to: { path: `^frontend/src/(${frontendLayers.slice(0, index + 1).join("|")})/` },
    })),
    {
      name: "frontend-slice-uses-public-entrypoint",
      severity: "error",
      from: { path: "^frontend/src/([^/]+)/([^/]+)/" },
      to: {
        path: "^frontend/src/(features|entities|widgets)/[^/]+/",
        pathNot: ["^frontend/src/$1/$2/", "^frontend/src/(features|entities|widgets)/[^/]+/index\\.[cm]?[jt]sx?$"],
      },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    exclude: { path: "(^|/)(node_modules|dist|\\.next|\\.venv|\\.remotion)(/|$)" },
    tsPreCompilationDeps: true,
    tsConfig: { fileName: existsSync("frontend/tsconfig.json") ? "frontend/tsconfig.json" : "tsconfig.base.json" },
    enhancedResolveOptions: {
      exportsFields: ["exports"],
      conditionNames: ["import", "require", "node", "default", "types"],
    },
  },
};
