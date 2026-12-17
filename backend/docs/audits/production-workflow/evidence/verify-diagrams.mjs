import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "../../../../../frontend/node_modules/@playwright/test/index.mjs";

const distribution = process.env.APVE_AUDIT_MERMAID_JS ??
  join(process.env.TEMP ?? "/tmp", "apve-audit-mermaid", "node_modules", "mermaid", "dist", "mermaid.min.js");
const executablePath = process.env.APVE_AUDIT_BROWSER ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const browser = await chromium.launch({ executablePath });
try {
  const page = await browser.newPage();
  await page.addScriptTag({ path: distribution });
  const cases = [
    ["01-end-to-end.mmd", "flowchart-v2"],
    ["02-payload-transformation.mmd", "sequence"],
    ["03-state-machine.mmd", "stateDiagram"],
    ["04-routing-readiness.mmd", "flowchart-v2"],
    ["05-template-workflow.mmd", "flowchart-v2"],
    ["06-narrative-workflow.mmd", "flowchart-v2"],
    ["07-provider-auth.mmd", "flowchart-v2"],
    ["07-provider-architecture.mmd", "flowchart-v2"],
    ["07-provider-sequence.mmd", "sequence"],
  ];
  for (const [index, [file, expected]] of cases.entries()) {
    const source = await readFile(new URL(`../${file}`, import.meta.url), "utf8");
    const output = await page.evaluate(async ({ source, index }) => {
      window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
      const parsed = await window.mermaid.parse(source);
      const rendered = await window.mermaid.render(`audit-${index}`, source);
      return { type: parsed.diagramType, svg: rendered.svg.startsWith("<svg") };
    }, { source, index });
    assert.equal(output.type, expected);
    assert.equal(output.svg, true);
    console.log(`${file}: ${output.type}; parse y SVG válidos`);
  }
  const workflow = await readFile(new URL("../../../../src/apve/modules/production/domain/workflow.py", import.meta.url), "utf8");
  const states = [...workflow.matchAll(/^    ([A-Z_]+) = "\1"$/gm)].map((part) => part[1]);
  assert.equal(states.length, 21);
  const diagram = await readFile(new URL("../03-state-machine.mmd", import.meta.url), "utf8");
  for (const state of states) assert.match(diagram, new RegExp(`\\b${state}\\b`));
  console.log(`Diagrama de estados: ${states.length} nombres de State trazados`);
} finally {
  await browser.close();
}
