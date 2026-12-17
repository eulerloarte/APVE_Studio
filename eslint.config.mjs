import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

const privateWorkspaceImports = {
  regex: "^@apve/[^/]+/(?:src|private|internal)(?:/|$)",
  message: "Import the package's public exports.",
};

export default defineConfig([
  globalIgnores(["**/dist/**", "**/.next/**", "**/.remotion/**", "**/.venv/**", "**/generated/**", "**/next-env.d.ts"]),
  {
    files: ["**/*.{ts,tsx,mts,cts}"],
    extends: [tseslint.configs.recommended],
    linterOptions: { reportUnusedDisableDirectives: "error" },
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/ban-ts-comment": [
        "error",
        {
          "ts-check": false,
          "ts-expect-error": true,
          "ts-ignore": true,
          "ts-nocheck": true,
        },
      ],
      "no-restricted-imports": ["error", { patterns: [privateWorkspaceImports] }],
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
    },
  },
  {
    files: ["frontend/src/**/*.{ts,tsx}"],
    ignores: ["frontend/src/shared/hooks/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            {
              name: "react",
              importNames: ["useEffect"],
              message: "Derive state during render or use an approved synchronization hook.",
            },
            "@openai/codex-sdk",
            "amqplib",
            "@remotion/renderer",
            "@remotion/bundler",
          ],
          patterns: [privateWorkspaceImports, { group: ["node:*"] }],
        },
      ],
      "no-restricted-syntax": [
        "error",
        {
          selector: "MemberExpression[property.name='useEffect'], MemberExpression[computed=true][property.value='useEffect']",
          message: "Use an approved synchronization hook.",
        },
      ],
    },
  },
  {
    files: ["backend/packages/{audio-composition,characters,component-registry,data-visualization,motion,scene-compiler,templates,themes,typography,video-compositions,video-dsl,visual-2d,visual-3d}/src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-globals": ["error", "setTimeout", "setInterval", "requestAnimationFrame"],
      "no-restricted-syntax": [
        "error",
        {
          selector: "MemberExpression[object.name='Math'][property.name='random'], MemberExpression[object.name='Math'][property.value='random']",
          message: "Use a seeded random source keyed by the scene and frame.",
        },
        {
          selector: "NewExpression[callee.name='Date'][arguments.length=0], CallExpression[callee.name='Date'], MemberExpression[object.name=/^(Date|performance)$/][property.name='now'], MemberExpression[object.name=/^(Date|performance)$/][property.value='now']",
          message: "Derive animation time from frame index and FPS.",
        },
        {
          selector: "MemberExpression[object.name=/^(globalThis|window|self)$/][property.name=/^(setTimeout|setInterval|requestAnimationFrame)$/], MemberExpression[object.name=/^(globalThis|window|self)$/][property.value=/^(setTimeout|setInterval|requestAnimationFrame)$/]",
          message: "Derive animation time from frame index and FPS.",
        },
      ],
    },
  },
]);
