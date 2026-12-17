import type {Page} from "@playwright/test";

export const demoProject={
  id:"d80a4575-b071-4528-9b5e-30e5a7e02906",name:"Proyecto de demostración",description:"Proyecto de prueba de Studio",
};

export async function mockCatalog(page:Page,projects=[demoProject]) {
  const headers={"access-control-allow-origin":"*"};
  const projectConfigs=new Map<string,Record<string,unknown>>();
  await page.route((url)=>url.pathname==="/api/v1/projects",(route)=>{
    const params=new URL(route.request().url()).searchParams;
    const offset=Number(params.get("offset") ?? 0);
    const limit=Number(params.get("limit") ?? 50);
    return route.fulfill({json:projects.slice(offset,offset+limit),headers});
  });
  await page.route((url)=>/^\/api\/v1\/projects\/[^/]+\/config$/.test(url.pathname),(route)=>{
    const key=route.request().url();
    if(route.request().method()==="PUT"){
      const {expectedRevision,plan,draftVoiceProfileId,skin}=route.request().postDataJSON();
      projectConfigs.set(key,{revision:expectedRevision+1,plan,draftVoiceProfileId,skin,updatedAt:null});
    }
    return route.fulfill({json:projectConfigs.get(key) ?? {revision:0,plan:null,draftVoiceProfileId:null,skin:null,updatedAt:null},headers});
  });
}

export async function openProject(page:Page,name=demoProject.name) {
  const card=page.getByRole("article").filter({has:page.getByRole("heading",{name,exact:true})});
  await card.getByRole("button",{name:"Abrir proyecto"}).click();
}
