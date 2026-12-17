import {readFile} from "node:fs/promises";
import {expect,test} from "@playwright/test";
import {demoProject,mockCatalog,openProject} from "./project-fixtures.js";

test("edits a scene and opens an original template",async ({page})=>{
  await mockCatalog(page);
  await page.goto("/");
  await openProject(page);
  await expect(page.getByRole("heading",{name:"Del comando al fotograma",exact:true})).toBeVisible();
  const scenes=page.getByRole("region",{name:"Escenas"});
  await scenes.getByRole("button",{name:/Recursos que se reutilizan/}).click();
  const title=page.getByRole("textbox",{name:"Título de escena"});
  await expect(title).toHaveValue("Recursos que\nse reutilizan");
  await title.fill("Recursos del equipo");
  await expect(scenes.getByRole("button",{name:/Recursos del equipo/})).toBeVisible();
  await expect(page.getByText("Cambios guardados",{exact:true})).toBeVisible();
  await scenes.getByRole("button",{name:"Añadir escena",exact:true}).first().click();
  await expect(scenes.getByRole("button",{name:/Nueva escena/})).toBeVisible();
  await page.getByRole("button",{name:"Eliminar escena"}).click();
  await expect(scenes.getByRole("button",{name:/Nueva escena/})).toHaveCount(0);
  await page.getByRole("button",{name:"Plantillas",exact:true}).click();
  const offices=page.locator("article").filter({has:page.getByRole("heading",{name:"La oficina que recuperó su mañana"})});
  await offices.getByRole("button",{name:"Abrir en Studio"}).click();
  await expect(page.getByRole("heading",{name:"La oficina que recuperó su mañana",exact:true})).toBeVisible();
  await expect(page.getByRole("slider",{name:"Posición del timeline"})).toBeVisible();
});

test("opens a project from the paginated catalog and scopes its production and queue views",async ({page})=>{
  const projects=[...Array.from({length:100},(_,index)=>({...demoProject,id:`test-${index}`,name:`Prueba ${index+1}`})),demoProject];
  await mockCatalog(page,projects);
  const scopedRequests:string[]=[];
  await page.route((url)=>url.pathname==="/api/v1/productions",async(route)=>{
    const id=new URL(route.request().url()).searchParams.get("projectId") ?? "";
    scopedRequests.push(id);
    await route.fulfill({json:[{id:"production",brief:{mode:"MANUAL",topic:id===demoProject.id ? "Solo del proyecto abierto" : "Producción de otro proyecto"},state:"CREATED"}],headers:{"access-control-allow-origin":"*"}});
  });
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"Catálogo de proyectos"})).toBeVisible();
  await expect(page.locator(".navigation")).toHaveCount(0);
  await expect(page.getByRole("region",{name:"Previsualización"})).toHaveCount(0);
  await page.getByRole("textbox",{name:"Buscar proyectos"}).fill(demoProject.name);
  await openProject(page);
  await expect(page.getByRole("region",{name:"Previsualización"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Inicio",exact:true})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Proyectos",exact:true})).toHaveCount(0);
  await expect(page.locator(".topbar").getByRole("button",{name:"Nueva producción"})).toHaveCount(0);
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await expect(page.getByRole("button",{name:"Nueva producción"})).toBeVisible();
  await expect(page.getByText("Solo del proyecto abierto")).toBeVisible();
  await page.getByRole("button",{name:"Cola",exact:true}).click();
  await expect(page.getByText("Solo del proyecto abierto")).toBeVisible();
  expect(scopedRequests.length).toBeGreaterThan(0);
  expect(new Set(scopedRequests)).toEqual(new Set([demoProject.id]));
  await page.getByRole("button",{name:"Cambiar proyecto"}).click();
  await expect(page.getByRole("heading",{name:"Catálogo de proyectos"})).toBeVisible();
  await openProject(page,"Prueba 1");
  await expect(page.getByRole("region",{name:"Previsualización"})).toBeVisible();
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await expect(page.getByText("Producción de otro proyecto")).toBeVisible();
  await expect(page.getByText("Solo del proyecto abierto")).toHaveCount(0);
});

test("keeps the same draft and explains a worker outage before retrying",async ({page})=>{
  await mockCatalog(page);
  const calls:string[]=[];
  const headers={"access-control-allow-origin":"*"};
  let item={id:"render-once",projectId:demoProject.id,state:"PLAN_VALIDATED",version:2,planVersion:1,executionVersion:1,brief:{mode:"MANUAL"}};
  let starts=0;
  await page.route((url)=>url.pathname.startsWith("/api/v1/productions"),async(route)=>{
    const path=new URL(route.request().url()).pathname;
    if(route.request().method()==="POST"){
      calls.push(path.split("/").at(-1) ?? "");
      if(path.endsWith("/productions"))expect(route.request().postDataJSON()).toMatchObject({brief:{mode:"MANUAL"},planOrigin:"reused",plan:{scenes:expect.any(Array)}});
      if(path.endsWith("/start")){
        expect(route.request().postDataJSON()).toEqual({action:"render",expectedVersion:2,expectedPlanVersion:1});
        if(++starts===1)return route.fulfill({status:503,json:{ready:false,issues:[{
          category:"execution",code:"CONSUMER_MISSING",message:"La cola apve.render.compile no tiene consumidores.",
        }]},headers});
        item={...item,state:"COMPILING",version:4};
      }
      return route.fulfill({json:item,headers});
    }
    return route.fulfill({json:path.endsWith(item.id) ? item : [],headers});
  });
  await page.goto("/");
  await openProject(page);
  await page.getByRole("button",{name:"Renderizar plan vigente",exact:true}).click();
  await expect(page.getByRole("alert").filter({hasText:"La cola apve.render.compile no tiene consumidores."})).toBeVisible();
  await expect(page.getByRole("dialog",{name:"Nueva producción"})).toHaveCount(0);
  await page.getByRole("button",{name:"Renderizar plan vigente",exact:true}).click();
  await expect(page.locator(".production-state")).toHaveText("Compilando");
  expect(calls).toEqual(["productions","start","start"]);
});

test("selects three modes and reuses a plan in Assisted review without generating",async ({page})=>{
  await mockCatalog(page);
  const headers={"access-control-allow-origin":"*"};
  const starts:unknown[]=[];
  let item:Record<string,unknown>={};
  let plans:unknown[]=[];
  await page.route((url)=>url.pathname.startsWith("/api/v1/productions"),async(route)=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/productions") && route.request().method()==="POST"){
      const body=route.request().postDataJSON();
      expect(body).toMatchObject({brief:{mode:"ASSISTED",executionPolicy:"REVIEW_REQUIRED"},planOrigin:"reused"});
      expect(body.brief).not.toHaveProperty("narrativeProfile");
      plans=[{version:1,origin:"reused",plan:body.plan}];
      item={id:"assisted-review",state:"PLAN_VALIDATED",version:2,planVersion:1,executionVersion:1,brief:body.brief};
      return route.fulfill({json:item,headers});
    }
    if(path.endsWith("/start")){
      starts.push(route.request().postDataJSON());
      item={...item,state:"COMPILING",version:4};
      return route.fulfill({json:item,headers});
    }
    return route.fulfill({json:path.endsWith("/plans") ? plans : path.endsWith("/assisted-review") ? item : [],headers});
  });
  await page.goto("/");
  await openProject(page);
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await page.getByRole("button",{name:"Nueva producción",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Nueva producción"});
  const mode=dialog.getByLabel("Modo de producción");
  await expect(mode.getByRole("option")).toHaveText(["Manual","Plantilla","Asistido"]);
  await mode.selectOption("ASSISTED");
  await expect(dialog.getByLabel("Política de ejecución")).toHaveValue("REVIEW_REQUIRED");
  await dialog.getByLabel("Plan inicial").selectOption("reuse");
  await dialog.locator('select[name="audioMode"]').selectOption("none");
  await dialog.getByRole("button",{name:"Crear producción"}).click();
  await expect(page.getByText("Plan reutilizado · v1")).toBeVisible();
  await expect(page.getByRole("button",{name:"Generar un plan nuevo"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Renderizar plan vigente"})).toHaveCount(0);
  expect(starts).toEqual([]);
  await page.getByRole("button",{name:"Aprobar plan y renderizar"}).click();
  await expect(page.locator(".production-state")).toHaveText("Compilando");
  expect(starts).toEqual([{action:"approve",expectedVersion:2,expectedPlanVersion:1}]);
});

test("connects a ChatGPT account from Settings and selects it for Assisted narrative",async ({page,context})=>{
  await mockCatalog(page);
  const headers={"access-control-allow-origin":"*"};
  let authorized=false;
  let loginMethod="";
  await context.route((url)=>url.pathname==="/api/v1/creative/chatgpt/login",(route)=>{
    loginMethod=route.request().method();
    authorized=true;
    return route.fulfill({contentType:"text/html",body:"Cuenta conectada. Vuelve a Studio."});
  });
  await page.route((url)=>url.pathname==="/health/live",(route)=>route.fulfill({json:{status:"ok"},headers}));
  for(const path of ["/api/v1/media/voices","/api/v1/registry/resources"]) {
    await page.route((url)=>url.pathname===path,(route)=>route.fulfill({json:[],headers}));
  }
  await page.route((url)=>url.pathname==="/api/v1/creative/providers",(route)=>route.fulfill({json:{
    defaults:{schemaVersion:"1.0.0",narrativeProvider:"CODEX_SDK",audiovisualProvider:"CODEX_SDK",timeoutSeconds:120,concurrency:1},
    codex:{narrative:[],audiovisual:[],models:[
      {slug:"codex-luna",displayName:"Codex Luna",reasoningEfforts:["low"]},
      {slug:"codex-sol",displayName:"Codex Sol",reasoningEfforts:["low","high"]},
    ]},
    chatGPT:authorized ? {
      configured:true,enabled:true,authorization:"authorized",account:"prueba@example.test",
      models:[
        {slug:"astra-simulado",displayName:"Astra",reasoningEfforts:["low"],defaultReasoningEffort:"low"},
        {slug:"sol-simulado",displayName:"Sol",reasoningEfforts:["low","high"],defaultReasoningEffort:"low"},
      ],
      message:"El plan de ChatGPT está habilitado para la narrativa.",
    } : {configured:true,enabled:false,authorization:"unverified",message:"Conecta tu cuenta."},
  },headers}));
  await page.route((url)=>url.pathname==="/api/v1/productions",(route)=>{
    if(route.request().method()!=="POST")return route.fulfill({json:[],headers});
    const payload=route.request().postDataJSON();
    expect(payload).toMatchObject({
      narrativeProvider:"CHATGPT",chatgptNarrative:{model:"sol-simulado",reasoningEffort:"high"},
      codexSelection:{model:"codex-sol",reasoningEffort:"high"},
      brief:{mode:"ASSISTED",executionPolicy:"REVIEW_REQUIRED",narrativeProfile:{typologies:["tecnico-consola","comparativa-negocios"]}},
    });
    return route.fulfill({status:201,json:{id:"simulated",state:"CREATED",version:1,planVersion:0,brief:payload.brief},headers});
  });
  await page.goto("/");
  await openProject(page);
  await page.getByRole("button",{name:"Configuración",exact:true}).click();
  await expect(page.getByRole("button",{name:"Preferencias de producción"})).toHaveCount(0);
  const login=context.waitForEvent("page");
  await page.getByRole("button",{name:"Continuar con ChatGPT"}).click();
  const tab=await login;
  await expect(tab.getByText("Cuenta conectada. Vuelve a Studio.")).toBeVisible();
  expect(loginMethod).toBe("POST");
  await tab.close();
  await page.getByRole("button",{name:"Actualizar estado"}).click();
  await expect(page.getByText("Cuenta registrada prueba@example.test")).toBeVisible();
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await page.getByRole("button",{name:"Nueva producción",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Nueva producción"});
  await dialog.getByLabel("Modo de producción").selectOption("ASSISTED");
  const codexModel=dialog.getByLabel("Modelo de Codex SDK");
  const codexEffort=dialog.getByRole("combobox",{name:"Nivel de razonamiento de Codex SDK",exact:true});
  await codexModel.selectOption("codex-sol");
  await codexEffort.selectOption("high");
  await codexModel.selectOption("codex-luna");
  await expect(codexEffort).toHaveValue("");
  await codexModel.selectOption("codex-sol");
  await codexEffort.selectOption("high");
  await dialog.getByLabel("Proveedor narrativo").selectOption("CHATGPT");
  await expect(codexModel).toHaveValue("codex-sol");
  await expect(dialog.getByText("ChatGPT para narrativa · Codex SDK para composición")).toBeVisible();
  const model=dialog.getByLabel("Modelo narrativo");
  const effort=dialog.getByRole("combobox",{name:"Nivel de razonamiento",exact:true});
  await expect(model).toHaveValue("");
  await expect(effort).toBeDisabled();
  await model.selectOption("sol-simulado");
  await effort.selectOption("high");
  await dialog.getByText("Tipologías de nicho · Automático",{exact:true}).click();
  const niches=dialog.getByRole("group",{name:"Tipologías de nicho"});
  await expect(niches.getByRole("checkbox")).toHaveCount(4);
  await niches.getByRole("checkbox",{name:"Historia tecnológica"}).check();
  await niches.getByRole("button",{name:"Usar automático"}).click();
  await expect(niches.getByRole("checkbox",{name:"Historia tecnológica"})).not.toBeChecked();
  await niches.getByRole("checkbox",{name:"Técnico de consola"}).check();
  await niches.getByRole("checkbox",{name:"Comparativas de negocio"}).check();
  await model.selectOption("astra-simulado");
  await expect(effort).toHaveValue("");
  await expect(effort.locator("option[value=high]")).toHaveCount(0);
  await model.selectOption("sol-simulado");
  await effort.selectOption("high");
  await dialog.getByLabel("Instrucciones creativas").fill("Explica el resultado del turno.");
  await dialog.locator('select[name="audioMode"]').selectOption("none");
  const created=page.waitForResponse((response)=>response.url().endsWith("/api/v1/productions") && response.request().method()==="POST");
  await dialog.getByRole("button",{name:"Crear producción"}).click();
  expect((await created).status()).toBe(201);
});

test("reviews a simulated creative result through the isolated Production Orchestrator",async ({page})=>{
  test.skip(process.env.APVE_E2E_READINESS!=="1","Requiere la API aislada y consumidores de prueba.");
  const first="  Vemos el medidor.\n";
  const last="Comparamos las lecturas.  ";
  await page.goto("/");
  await openProject(page,"Disponibilidad E2E");
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await page.getByRole("button",{name:"Nueva producción",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Nueva producción"});
  const providers=page.waitForResponse((response)=>response.url().endsWith("/api/v1/creative/providers") && response.ok());
  await dialog.getByLabel("Modo de producción").selectOption("ASSISTED");
  await providers;
  const provider=dialog.getByLabel("Proveedor narrativo");
  await expect(provider).toHaveValue("CODEX_SDK");
  await expect(provider.locator('option[value="CHATGPT"]')).toBeDisabled();
  await dialog.getByLabel("Instrucciones creativas").fill("Explica el consumo del turno.");
  await dialog.getByText("Entradas complementarias",{exact:true}).click();
  await dialog.getByLabel("Guion literal").fill(first+last);
  await dialog.getByLabel("Descripción visual complementaria").fill("Deja una pausa visual entre las lecturas.");
  await dialog.locator('select[name="audioMode"]').selectOption("none");
  const saved=page.waitForResponse((response)=>response.url().endsWith("/api/v1/productions") && response.request().method()==="POST");
  await dialog.getByRole("button",{name:"Crear producción"}).click();
  const created=await saved;
  expect(created.status()).toBe(201);
  expect(created.request().postDataJSON()).toMatchObject({narrativeProvider:"CODEX_SDK",brief:{
    mode:"ASSISTED",creativePrompt:"Explica el consumo del turno.",
    narrativeDescription:"Deja una pausa visual entre las lecturas.",script:first+last,
  }});
  const plans=page.waitForResponse(async(response)=>/\/productions\/[^/]+\/plans$/.test(response.url()) &&
    response.ok() && (await response.json()).some((item:{version:number})=>item.version===1));
  await page.getByRole("button",{name:"Generar un plan nuevo"}).click();
  await expect(page.getByText("Plan generado con Codex · v1")).toBeVisible({timeout:20_000});
  const [revision]=await (await plans).json();
  expect(revision.plan.scenes).toMatchObject([
    {narration:first,narrativeTrace:{delivery:"spoken"}},
    {narrativeTrace:{delivery:"silent",segmentIds:[]}},
    {narration:last,narrativeTrace:{delivery:"spoken"}},
  ]);
  expect(revision.plan.scenes[1]).not.toHaveProperty("narration");
  await expect(page.locator(".production-state")).toHaveText("Plan validado");
  await page.getByRole("button",{name:"Aprobar plan y renderizar"}).click();
  await expect(page.locator(".production-state")).toHaveText("Compilando");
});

test("materializes a native template with the parameters advertised by the isolated API",async ({page})=>{
  test.skip(process.env.APVE_E2E_READINESS!=="1","Requiere el registro y la API aislados.");
  await page.goto("/");
  await openProject(page,"Disponibilidad E2E");
  await page.getByRole("button",{name:"Producciones",exact:true}).click();
  await page.getByRole("button",{name:"Nueva producción",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Nueva producción"});
  await dialog.getByLabel("Modo de producción").selectOption("TEMPLATE");
  await dialog.locator('select[name="templateId"]').selectOption("template.data-story");
  await expect(dialog.getByLabel("Instrucciones creativas")).toHaveCount(0);
  await expect(dialog.getByLabel("Tema",{exact:true})).toHaveValue("");
  await dialog.getByLabel("Tema",{exact:true}).fill("Consumo nuevo de Studio");
  await dialog.locator('select[name="audioMode"]').selectOption("none");
  await dialog.getByLabel("Dataset (array JSON)").fill(JSON.stringify([{
    schemaVersion:"1.0.0",id:"studio-consumo",title:"Consumo medido",source:{name:"Medidor Studio"},
    columns:[{key:"mes",label:"Mes",kind:"category"},{key:"energia",label:"Energía",kind:"number",unit:"kWh"}],
    rows:[{mes:"Enero",energia:35},{mes:"Febrero",energia:29}],
  }]));
  await dialog.getByLabel(/Clave de columna de etiquetas/).fill("mes");
  await dialog.getByLabel(/Clave de columna numérica/).fill("energia");
  const saved=page.waitForResponse((response)=>response.url().endsWith("/api/v1/productions") && response.request().method()==="POST");
  await dialog.getByRole("button",{name:"Crear producción"}).click();
  const response=await saved;
  expect(response.status()).toBe(201);
  expect(response.request().postDataJSON()).toMatchObject({
    brief:{mode:"TEMPLATE",template:{componentId:"template.data-story",version:"3.0.0"},
      templateParameters:{labelColumn:"mes",valueColumn:"energia"}},
  });
  expect(response.request().postDataJSON()).not.toHaveProperty("plan");
  await expect(page.getByRole("heading",{name:"Consumo nuevo de Studio",exact:true})).toBeVisible();
  await expect(page.getByText("Plan de plantilla · v1")).toBeVisible();
});

test("renders a Studio draft with narration after silent scenes",async ({page,request},testInfo)=>{
  test.skip(process.env.APVE_E2E_LIVE!=="1","Requiere API, PostgreSQL/RabbitMQ y workers aislados.");
  test.setTimeout(440_000);
  const project=`Studio E2E ${Date.now()}`;
  const api=process.env.NEXT_PUBLIC_APVE_API_URL ?? "http://127.0.0.1:8000";
  await page.goto("/");
  await page.getByRole("button",{name:"Nuevo proyecto"}).click();
  await page.getByLabel("Nombre del proyecto").fill(project);
  const savedProject=page.waitForResponse((response)=>response.url()===`${api}/api/v1/projects`&&response.request().method()==="POST");
  await page.getByRole("button",{name:"Crear proyecto"}).click();
  const {id}=await (await savedProject).json() as {id:string};
  try{
    await openProject(page,project);
    const scenes=page.getByRole("region",{name:"Escenas"});
    await expect(scenes).toBeVisible();
    const sceneButtons=scenes.locator(".scene-item");
    const sceneCount=await sceneButtons.count();
    for(let index=0;index<sceneCount;index++){
      await sceneButtons.nth(index).click();
      await page.getByRole("spinbutton",{name:"Duración de escena"}).fill(index===sceneCount-1 ? "5" : "1");
    }
    await page.getByRole("tab",{name:"Guion"}).click();
    await page.getByRole("textbox",{name:"Narración",exact:true}).fill("La voz comienza en la última escena.");
    const start=page.waitForResponse((response)=>response.url().endsWith("/start")&&response.request().method()==="POST");
    await page.getByRole("button",{name:"Renderizar plan vigente",exact:true}).click();
    await expect(page.getByRole("dialog",{name:"Nueva producción"})).toHaveCount(0);
    const started=await start;
    expect(started.ok()).toBeTruthy();
    await expect(page.locator(".production-state")).toHaveText("Completada",{timeout:400_000});
    const production=await started.json() as {id:string};
    const artifacts=await (await request.get(`${api}/api/v1/productions/${production.id}/artifacts`)).json() as {id:string;uri:string}[];
    const compiled=artifacts.find((entry)=>entry.uri.endsWith("/compiled.json"));
    expect(compiled).toBeDefined();
    const dsl=await (await request.get(`${api}/api/v1/media/artifacts/${encodeURIComponent(compiled!.id)}`)).json();
    const voice=dsl.tracks.find((track:{kind:string})=>track.kind==="audio").clips[0];
    const captions=dsl.tracks.find((track:{kind:string})=>track.kind==="captions").clips[0].captions;
    expect(voice.startFrame).toBe((sceneCount-1)*dsl.fps);
    expect(captions.cues[0].startUs).toBeGreaterThanOrEqual((sceneCount-1)*1_000_000);
    const download=page.getByRole("link",{name:"Descargar MP4"});
    await expect(download).toBeVisible({timeout:405_000});
    const href=await download.getAttribute("href");
    const response=await request.get(href ?? "",{headers:{Range:"bytes=0-63"}});
    expect([200,206]).toContain(response.status());
    expect(response.headers()["content-type"]).toContain("video/mp4");
    expect(response.headers()["content-disposition"]).toContain("attachment");
    const downloaded=page.waitForEvent("download",{timeout:20_000});
    await download.click();
    const file=await downloaded;
    expect(file.suggestedFilename()).toMatch(/\.mp4$/i);
    const saved=testInfo.outputPath("studio-final.mp4");
    await file.saveAs(saved);
    const media=await readFile(saved);
    expect(media.length).toBeGreaterThan(10_000);
    expect(media.subarray(4,8).toString("ascii")).toBe("ftyp");
    await testInfo.attach("Studio MP4",{path:saved,contentType:"video/mp4"});
  }finally{
    await request.delete(`${api}/api/v1/projects/${id}`);
  }
});

test("exposes an approved notification in the registry and Studio preview",async ({page})=>{
  test.skip(process.env.APVE_E2E_NOTIFICATION!=="1","Requiere el componente 1.1.0 aprobado en un catálogo aislado.");
  await mockCatalog(page);
  await page.goto("/");
  await openProject(page);
  await page.getByRole("button",{name:"Recursos",exact:true}).click();
  await page.getByRole("textbox",{name:"Buscar en el registro"}).fill("notification-banner");
  const approved=page.locator("article").filter({has:page.getByRole("heading",{name:"Notificación de flujo",exact:true})});
  await expect(approved.getByText("APPROVED · APVE-ORIGINAL")).toBeVisible();

  await page.getByRole("button",{name:"Studio",exact:true}).click();
  await page.getByText("Agregar capa desde el registro",{exact:true}).click();
  await page.getByRole("combobox",{name:"Nuevo componente"}).selectOption("interface.notification-banner");
  const preview=page.getByRole("region",{name:"Previsualización"});
  await expect(preview.getByText("Notificación de flujo",{exact:true}).first()).toBeVisible();
});

test("restores project settings and template revisions, downloads narration and deletes the project",async ({page,request},testInfo)=>{
  test.skip(process.env.APVE_E2E_PROJECTS!=="1","Requiere guiones narrados, una voz Piper local y los workers activos.");
  test.setTimeout(420_000);
  const name=`Studio voz local ${Date.now()}`;
  const api=process.env.NEXT_PUBLIC_APVE_API_URL ?? "http://127.0.0.1:8000";
  const project=page.getByRole("article").filter({has:page.getByRole("heading",{name,exact:true})});
  await page.goto("/");
  const go=(label:string)=>page.locator(".navigation").getByRole("button",{name:label,exact:true}).click();
  await page.getByRole("button",{name:"Nuevo proyecto"}).click();
  await page.getByLabel("Nombre del proyecto").fill(name);
  const created=page.waitForResponse((response)=>response.url()===`${api}/api/v1/projects` && response.request().method()==="POST");
  await page.getByRole("button",{name:"Crear proyecto"}).click();
  const {id}=await (await created).json() as {id:string};
  try{
    await openProject(page,name);
    const inspector=page.getByRole("region",{name:"Inspector"});
    await expect(inspector.getByRole("button",{name:/Guardar|Aplicar/})).toHaveCount(0);
    const savedTitle=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`)&&response.request().method()==="PUT");
    await page.getByRole("textbox",{name:"Título de escena"}).fill("Proyecto con voz local");
    expect((await savedTitle).ok()).toBeTruthy();
    const layerRemovals=inspector.getByRole("button",{name:/^Eliminar capa/});
    const layerCount=await layerRemovals.count();
    expect(layerCount).toBeGreaterThan(1);
    const savedDeletion=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`)&&response.request().method()==="PUT");
    await layerRemovals.last().click();
    expect((await savedDeletion).ok()).toBeTruthy();
    await go("Configuración");
    await expect(page.getByRole("region",{name:"Voces locales"}).getByText("Disponible",{exact:true})).toHaveCount(4);
    await page.getByLabel("Tema de la interfaz").selectOption("plum");
    await page.getByLabel("Color de acento").fill("#cc88ee");
    const savedSkin=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`) && response.request().method()==="PUT");
    await page.getByRole("button",{name:"Guardar apariencia"}).click();
    expect((await savedSkin).ok()).toBeTruthy();

    await page.getByRole("button",{name:"Preferencias de producción"}).click();
    const config=page.getByRole("dialog",{name:"Configuración del proyecto"});
    await config.getByLabel("Objetivo",{exact:true}).fill("Recuperar el mismo objetivo después de recargar Studio");
    const savedConfig=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`) && response.request().method()==="PUT");
    await config.getByRole("button",{name:"Guardar configuración",exact:true}).click();
    expect((await savedConfig).ok()).toBeTruthy();
    await page.reload();
    await expect(page.getByRole("heading",{name:"Catálogo de proyectos"})).toBeVisible();
    await openProject(page,name);
    await expect(page.locator(".app-shell")).toHaveAttribute("data-skin","plum");
    await expect(page.getByRole("textbox",{name:"Título de escena"})).toHaveValue("Proyecto con voz local");
    await expect(layerRemovals).toHaveCount(layerCount-1);

    const secondScene=page.getByRole("region",{name:"Escenas"}).locator(".scene-item").nth(1);
    await secondScene.click();
    await page.getByRole("tab",{name:"Guion"}).click();
    const draftScript="Esta narración se escucha en la segunda escena del borrador.";
    const savedDraft=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`)&&response.request().method()==="PUT");
    await page.getByRole("textbox",{name:"Narración",exact:true}).fill(draftScript);
    const draftUpdate=await savedDraft;
    expect(draftUpdate.ok()).toBeTruthy();
    expect(draftUpdate.request().postDataJSON().plan.scenes[1].narration).toBe(draftScript);
    await page.getByRole("tab",{name:"Audio"}).click();
    const voiceSelect=page.getByRole("combobox",{name:"Voz de la producción"});
    await expect(voiceSelect.locator("option:not(:disabled)")).toHaveCount(4);
    const draftVoice=page.waitForResponse((response)=>response.url().endsWith(`/projects/${id}/config`)&&response.request().method()==="PUT");
    await voiceSelect.selectOption("es_MX-claude-high");
    expect((await draftVoice).ok()).toBeTruthy();
    await expect(inspector.getByRole("button",{name:/Usar voz local|Escuchar en escena|Guardar|Aplicar/})).toHaveCount(0);
    await page.getByRole("region",{name:"Previsualización"}).getByRole("button",{name:"Reproducir",exact:true}).click();
    const audition=page.locator("audio[aria-label='Narración de la escena en previsualización']");
    await expect(audition).toHaveAttribute("src",/^blob:/,{timeout:30_000});
    await expect.poll(()=>audition.evaluate((element)=>(element as HTMLAudioElement).currentTime)).toBeGreaterThan(0.1);
    await expect(secondScene).toHaveAttribute("aria-current","true");

    await go("Plantillas");
    await page.getByRole("article").filter({hasText:"La oficina que recuperó su mañana"}).getByRole("button",{name:"Abrir en Studio"}).click();
    const scenes=page.getByRole("region",{name:"Escenas"}).locator(".scene-item");
    while(await scenes.count()>1){
      await scenes.last().click();
      await page.getByRole("button",{name:"Eliminar escena"}).click();
    }
    await page.getByRole("tab",{name:"Guion"}).click();
    const narration=page.getByRole("textbox",{name:"Narración",exact:true});
    await narration.fill("Studio produce un video con una voz local en español.");
    await page.getByRole("button",{name:"Guardar como plantilla"}).click();
    await page.getByLabel("Nombre de la plantilla").fill("Plantilla con voz de prueba");
    await page.getByRole("button",{name:"Guardar plantilla",exact:true}).click();
    await expect(page.getByRole("button",{name:"Guardar revisión",exact:true})).toBeVisible();
    await narration.fill("Studio guarda la configuración del proyecto y genera la narración con una voz local.");
    await page.getByRole("button",{name:"Guardar revisión",exact:true}).click();
    await page.getByRole("button",{name:"Guardar plantilla",exact:true}).click();
    await expect(page.locator(".toast")).toContainText("revisión 2");
    const templates=await (await request.get(`${api}/api/v1/projects/${id}/templates`)).json() as {id:string;revision:number}[];
    expect(templates[0]?.revision).toBe(2);
    const original=await (await request.get(`${api}/api/v1/projects/${id}/templates/${templates[0]?.id}?revision=1`)).json();
    expect(original.plan.scenes[0].narration).toContain("produce un video");

    await go("Producciones");
    await page.getByRole("button",{name:"Nueva producción",exact:true}).click();
    const brief=page.getByRole("dialog",{name:"Nueva producción"});
    await expect(brief.getByLabel("Objetivo",{exact:true})).toHaveValue("Recuperar el mismo objetivo después de recargar Studio");
    await expect(brief.getByRole("combobox",{name:"Narración",exact:true})).toHaveValue("generated");
    await expect(brief.getByRole("combobox",{name:"Voz local",exact:true}).locator("option").first()).toHaveText(/Predeterminada/);
    await brief.getByRole("combobox",{name:"Narración",exact:true}).selectOption("none");
    await brief.getByRole("button",{name:"Crear producción"}).click();
    await expect(brief).toBeHidden();
    await expect(page.locator(".production-state")).toHaveText("Plan validado");
    await page.getByRole("tab",{name:"Guion"}).click();
    const savedScript=page.waitForResponse((response)=>response.url().endsWith("/plans")&&response.request().method()==="POST");
    await narration.fill("La prueba conserva el guion de la escena en Studio.");
    expect((await savedScript).ok()).toBeTruthy();
    await expect(inspector.getByRole("status")).toContainText("Cambios guardados");
    await page.getByRole("tab",{name:"Audio"}).click();
    await expect(page.getByText("Audio de salida · Sin narración configurada")).toBeVisible();
    const voiceSaved=page.waitForResponse((response)=>response.url().endsWith("/audio-settings")&&response.request().method()==="PUT");
    await voiceSelect.selectOption("es_ES-davefx-medium");
    expect((await voiceSaved).ok()).toBeTruthy();
    await expect(page.getByText(/Audio de salida · Davefx/)).toBeVisible();
    await page.getByRole("tab",{name:"Guion"}).click();
    const finalScript="Studio escucha este guion y lo usa en el render de la escena.";
    const applied=page.waitForResponse((response)=>response.url().endsWith("/plans")&&response.request().method()==="POST");
    await narration.fill(finalScript);
    const wav=page.waitForResponse((response)=>response.url().includes("/media/voices/")&&response.url().endsWith("/preview"),{timeout:30_000});
    await page.getByRole("region",{name:"Previsualización"}).getByRole("button",{name:"Reproducir",exact:true}).click();
    const updated=await applied;
    expect(updated.ok()).toBeTruthy();
    expect(updated.request().postDataJSON().plan.scenes[0].narration).toBe(finalScript);
    const sample=await wav;
    expect(sample.ok()).toBeTruthy();
    expect((await sample.body()).subarray(0,4).toString("ascii")).toBe("RIFF");
    await expect(audition).toHaveAttribute("src",/^blob:/);
    await expect.poll(()=>audition.evaluate((element)=>(element as HTMLAudioElement).currentTime)).toBeGreaterThan(0.1);
    await page.getByRole("button",{name:"Renderizar plan vigente",exact:true}).click();
    await expect(page.locator(".production-state")).toHaveText("Completada",{timeout:350_000});
    const preview=page.getByRole("region",{name:"Previsualización"});
    const volume=preview.getByRole("slider",{name:"Volumen de la previsualización"});
    await volume.fill("35");
    await preview.getByRole("button",{name:"Ver render"}).click();
    const video=preview.locator("video");
    await expect(video).toHaveJSProperty("volume",0.35);
    await preview.getByRole("button",{name:"Silenciar"}).click();
    await expect(video).toHaveJSProperty("muted",true);
    await preview.getByRole("button",{name:"Activar sonido"}).click();
    await expect(video).toHaveJSProperty("muted",false);
    await expect(video).toHaveJSProperty("volume",0.35);
    await preview.getByRole("button",{name:"Ver plan"}).click();
    await expect(volume).toHaveValue("35");
    await page.getByRole("tab",{name:"Audio"}).click();
    await expect(page.locator("audio[aria-label='Narración']")).toBeVisible();
    await expect(page.getByRole("heading",{name:"Subtítulos del render"})).toBeVisible();
    await expect(page.getByLabel("Subtítulos de la escena").getByText(/Studio escucha/)).toBeVisible();
    await expect(page.getByLabel("Palabras y tiempos").getByText(/\d+\.\d+ s/).first()).toBeVisible();
    const timing=page.getByLabel("JSON de palabras y tiempos");
    await expect(timing).toBeVisible();
    const {words}=JSON.parse(await timing.textContent() ?? "{}");
    expect(words[0]).toMatchObject({original:"Studio",startUs:expect.any(Number),endUs:expect.any(Number)});
    expect(words[0].endUs).toBeGreaterThan(words[0].startUs);
    await page.getByText("Editar propiedades JSON",{exact:true}).click();
    const subtitles=page.getByRole("textbox",{name:"JSON de subtítulos"});
    const track=JSON.parse(await subtitles.inputValue());
    track.cues[0].text="Texto revisado del subtítulo";
    const savedReview=page.waitForResponse((response)=>response.url().endsWith("/subtitle-review")&&response.request().method()==="PUT");
    await subtitles.fill(JSON.stringify(track,null,2));
    const review=await savedReview;
    expect(review.ok()).toBeTruthy();
    expect((await review.json()).revision).toBe(1);
    expect((await (await request.get(review.url())).json()).captionTrack.cues[0].text).toBe(track.cues[0].text);
    await expect(page.getByLabel("Subtítulos de la escena").getByText(track.cues[0].text)).toBeVisible();
    const downloaded=page.waitForEvent("download");
    await page.getByRole("link",{name:"Descargar MP4"}).click();
    const saved=testInfo.outputPath("studio-download-narrated.mp4");
    await (await downloaded).saveAs(saved);
    expect((await readFile(saved)).subarray(4,8).toString("ascii")).toBe("ftyp");

    await page.getByRole("button",{name:"Cambiar proyecto"}).click();
    await project.getByRole("button",{name:"Eliminar",exact:true}).click();
    await page.getByRole("alertdialog",{name:"Eliminar proyecto"}).getByRole("button",{name:"Eliminar proyecto"}).click();
    await expect(project).toHaveCount(0);
    expect((await request.get(`${api}/api/v1/projects/${id}/config`)).status()).toBe(404);
  }finally{
    const current=await request.get(`${api}/api/v1/projects/${id}/config`);
    if(current.ok())await request.delete(`${api}/api/v1/projects/${id}`,{timeout:45_000});
  }
});
