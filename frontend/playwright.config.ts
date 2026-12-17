import {defineConfig,devices} from "@playwright/test";

const browserExecutable=process.env.APVE_E2E_BROWSER;
const baseURL=process.env.APVE_STUDIO_URL ?? "http://127.0.0.1:3001";
const studioPort=new URL(baseURL).port || "3001";

export default defineConfig({
  testDir:"./tests",
  outputDir:process.env.APVE_E2E_OUTPUT_DIR ?? "test-results",
  timeout:45_000,
  retries:0,
  workers:1,
  reporter:"list",
  use:{
    baseURL,actionTimeout:15_000,trace:"retain-on-failure",video:"retain-on-failure",screenshot:"only-on-failure",
    ...(browserExecutable ? {launchOptions:{executablePath:browserExecutable}} : {}),
  },
  webServer:{
    command:`pnpm exec next dev --webpack --hostname 127.0.0.1 --port ${studioPort}`,
    url:baseURL,reuseExistingServer:true,timeout:120_000,
  },
  projects:[
    {name:"flows",testMatch:"**/flows.spec.ts",use:{...devices["Desktop Chrome"],viewport:{width:1440,height:960}}},
    {name:"visual",testMatch:"**/visual.spec.ts",use:{...devices["Desktop Chrome"],viewport:{width:1440,height:960}}},
  ],
});
