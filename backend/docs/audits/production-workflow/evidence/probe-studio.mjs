import assert from "node:assert/strict";
import { chromium } from "../../../../../frontend/node_modules/@playwright/test/index.mjs";

const studioUrl = process.env.APVE_AUDIT_STUDIO ?? "http://127.0.0.1:3001";
const executablePath = process.env.APVE_AUDIT_BROWSER ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const project = { id: "10000000-0000-4000-8000-000000000001", name: "Auditoría aislada" };
const productionId = "10000000-0000-4000-8000-000000000002";
const voice = {
  schemaVersion: "1.0.0", id: "es_ES-davefx-medium", label: "Voz de prueba",
  language: "es", available: true,
};
const dataset = {
  schemaVersion: "1.0.0", id: "audit-energia", title: "Energía de prueba",
  columns: [
    { key: "mes", label: "Mes", kind: "category" },
    { key: "energia", label: "Energía", kind: "number", unit: "kWh" },
  ],
  rows: [{ mes: "Enero", energia: 35 }, { mes: "Febrero", energia: 29 }],
  source: { name: "Tabla sintética de auditoría" },
};
const inputs = {
  prompt: ["Instrucciones creativas", "Propón tres escenas y muestra un contador."],
  description: ["Instrucciones creativas", "Abre con el problema, explica el ahorro y cierra con un consejo."],
  script: ["Guion", "Un pequeño cambio puede ahorrar energía."],
  dataset: ["Conjuntos de datos (JSON)", JSON.stringify([dataset])],
};
const modes = ["MANUAL", "TEMPLATE", "ASSISTED", "AUTOMATIC"];
const browser = await chromium.launch({ executablePath });

async function probe({ mode, input, audio = "none", empty = false, csv = false, custom = false, config = false }) {
  const page = await browser.newPage();
  const calls = [];
  let plan;
  let production;
  const label = { mode, input, audio, ...(empty && { empty }), ...(csv && { csv }), ...(custom && { custom }), ...(config && { config }) };
  try {
    await page.route("**/*", async (route) => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      const method = req.method();
      const reply = (json, status = 200) => route.fulfill({
        json, status, headers: { "access-control-allow-origin": "*", "access-control-allow-methods": "GET,POST,PUT,OPTIONS", "access-control-allow-headers": "content-type" },
      });
      const productionPath = `/api/v1/productions/${productionId}`;
      if (path === "/health/live") return reply({ status: "ok" });
      if (!path.startsWith("/api/v1/")) return method === "GET" ? route.continue() : route.abort();
      if (method === "OPTIONS") return reply(null);
      if (path === "/api/v1/projects") return reply([project]);
      if (path === `/api/v1/projects/${project.id}/config` && method === "GET") {
        return reply({ revision: 0, plan: null, preferences: null, skin: null, updatedAt: null });
      }
      if (path.endsWith("/templates")) {
        return reply(custom ? [{ id: "audit-template", name: "Plantilla propia de auditoría", revision: 1, plan: {
          schemaVersion: "1.0.0", title: "Plantilla propia", narrative: "Prueba aislada",
          scenes: [{ id: "audit", narrativePurpose: "Abrir", strategy: "composition", targetDurationSeconds: 71,
            layers: [{ componentId: "typography.animated-title", version: "1.0.0", props: { text: "Prueba" } }] }],
        } }] : []);
      }
      if (path === "/api/v1/media/voices") return reply([voice]);
      if (path === "/api/v1/analytics/datasets/import") {
        const fields = [...req.postData().matchAll(/name="([^"]+)"/g)].map((match) => match[1]);
        calls.push({ method, path, contentType: "multipart/form-data", fields });
        return reply(dataset);
      }
      if (method === "GET") {
        if (path === productionPath && production) return reply(production);
        if (path === `${productionPath}/plans` && plan) return reply([{ version: 1, plan }]);
        if (path.endsWith("/events")) return route.fulfill({
          body: ": prueba aislada\n\n", contentType: "text/event-stream",
          headers: { "access-control-allow-origin": "*" },
        });
        return reply([]);
      }
      const body = req.postDataJSON();
      calls.push({ method, path, body });
      if (path.endsWith("/config")) return reply({ revision: 1, ...body });
      if (path === "/api/v1/productions") {
        production = { id: productionId, projectId: project.id, state: "CREATED", version: 1,
          planVersion: 0, executionVersion: 1, brief: body.brief };
        return reply(production, 201);
      }
      if (path === `${productionPath}/plans`) {
        plan = body.plan;
        production = { ...production, state: "PLAN_VALIDATED", version: 2, planVersion: 1 };
        return reply(production, 201);
      }
      if (path === `${productionPath}/start`) {
        return reply({ ...production, state: plan ? "COMPILING" : "PLANNING" }, 202);
      }
      return route.abort();
    });
    await page.goto(studioUrl);
    await page.getByRole("button", { name: "Abrir proyecto" }).click();
    await page.getByRole("button", { name: "Producciones", exact: true }).click();
    await page.getByRole("button", { name: "Nueva producción", exact: true }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Modo de producción").selectOption(mode);
    if (custom) await dialog.getByRole("combobox", { name: "Plantilla", exact: true }).selectOption("audit-template");
    await dialog.getByLabel("Tema", { exact: true }).fill("Auditoría audiovisual");
    await dialog.getByLabel("Objetivo", { exact: true }).fill("Explicar una mejora");
    await dialog.getByLabel("Audiencia", { exact: true }).fill("Equipo de prueba");
    await dialog.getByLabel("Duración objetivo (s)").fill("72");
    await dialog.getByLabel("Idioma").selectOption("es-PE");
    await dialog.getByLabel("Entrada creativa").selectOption(input);
    await dialog.getByRole("combobox", { name: "Narración", exact: true }).selectOption(audio);
    if (audio === "generated") await dialog.getByRole("combobox", { name: "Voz local", exact: true }).selectOption(voice.id);
    if (csv) {
      await dialog.getByLabel("Archivo JSON, CSV o XLSX").setInputFiles({
        name: "energia.csv", mimeType: "text/csv", buffer: Buffer.from("mes,energia [kWh]\nEnero,35\nFebrero,29\n"),
      });
      await dialog.getByLabel("Fuente de los datos").fill("Tabla sintética de auditoría");
    } else if (!empty) {
      await dialog.getByRole("textbox", { name: inputs[input][0], exact: true }).fill(inputs[input][1]);
    }
    if (config) {
      const saved = page.waitForResponse((res) => res.url().endsWith("/config") && res.request().method() === "PUT");
      await dialog.getByRole("button", { name: "Guardar configuración" }).click();
      assert.equal((await saved).status(), 200);
      return { ...label, calls };
    }
    await dialog.getByRole("button", { name: "Crear producción" }).click();
    if (mode === "MANUAL" && audio === "generated" && input !== "script") {
      const alert = page.getByRole("alert").filter({ hasText: "Escribe una narración" });
      await alert.waitFor();
      return { ...label, calls, validation: await alert.innerText() };
    }
    await dialog.waitFor({ state: "hidden" });
    const awaitedStart = page.waitForResponse((res) => res.url().endsWith("/start"));
    await page.getByRole("button", { name: "Renderizar", exact: true }).click();
    assert.equal((await awaitedStart).status(), 202);
    assert.equal(calls.filter((call) => call.path === "/api/v1/productions").length, 1);
    return { ...label, calls };
  } catch (error) {
    throw new Error(JSON.stringify(label), { cause: error });
  } finally {
    await page.close();
  }
}

try {
  const matrix = [];
  const edgeCases = [];
  for (const mode of modes) {
    for (const input of Object.keys(inputs)) matrix.push(await probe({ mode, input }));
    edgeCases.push(await probe({ mode, input: "script", audio: "generated" }));
  }
  const extra = [
    { mode: "MANUAL", input: "prompt", audio: "generated" },
    { mode: "AUTOMATIC", input: "dataset", csv: true },
    { mode: "ASSISTED", input: "prompt", empty: true },
    { mode: "AUTOMATIC", input: "dataset", empty: true },
    { mode: "TEMPLATE", input: "dataset", custom: true },
    { mode: "AUTOMATIC", input: "description", config: true },
  ];
  for (const options of extra) edgeCases.push(await probe(options));
  console.log(JSON.stringify({ evidence: "HTTP capturado en Chrome. API y respuestas simuladas, cero escrituras en el despliegue.", matrix, edgeCases }, null, 2));
} finally {
  await browser.close();
}
