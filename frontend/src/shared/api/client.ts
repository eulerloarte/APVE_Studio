import type {ArtifactReference,AudioManifest,CaptionTrack,ChatGPTNarrativeSettings,CodexModelSelection,CreativePlan,CreativeProviderSettings,Dataset,NarrativeProfile,ProductionBrief,ResourceManifest,TemplateProfile,Typology,VoiceProfile,WordAlignment} from "@apve/contracts";

import type {components} from "./generated.js";

export const baseUrl = (process.env.NEXT_PUBLIC_APVE_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/,"");
export type Project = components["schemas"]["ProjectView"];
export type StudioSkin = components["schemas"]["ProjectSkin"];
export type ProjectConfig = Omit<components["schemas"]["ProjectConfigView"],"plan"> & {plan:CreativePlan|null};
export type ProjectTemplate = Omit<components["schemas"]["ProjectTemplateView"],"plan"|"profile"> & {plan:CreativePlan;profile?:TemplateProfile|null};
export type Production = Omit<components["schemas"]["ProductionView"],"brief"> & {brief:ProductionBrief};
export type Plan = Omit<components["schemas"]["PlanView"],"plan"> & {plan:CreativePlan};
export type NewBrief = Omit<ProductionBrief,"mode"|"narrativeProfile"> & {
  mode:components["schemas"]["NewProductionBrief"]["mode"];
  narrativeProfile?: Omit<NarrativeProfile,"typologies"> & {typologies?: Typology[]};
};
export type StartRequest = components["schemas"]["StartRequest"];
export type ExecutionPolicy = NonNullable<ProductionBrief["executionPolicy"]>;
export type ReadinessIssue = components["schemas"]["ReadinessIssue"];
export type NarrativeProvider=CreativeProviderSettings["narrativeProvider"];
export type CreativeProviders=components["schemas"]["CreativeProvidersView"];
export type ChatGPTModel=components["schemas"]["ChatGPTModel"];
export const chatGPTLoginUrl=`${baseUrl}/api/v1/creative/chatgpt/login`;
export type Artifact = components["schemas"]["ArtifactView"];
export type Voice = VoiceProfile;
export type SubtitleReview = {revision:number;executionVersion:number;captionTrack:CaptionTrack};
export type Template = {id:string;version:string;name?:string;description?:string;title?:string;plan?:CreativePlan;templateProfile?:TemplateProfile};
export type Skill = {id:string;version:string;description:string};
export type Usage = components["schemas"]["UsageSummary"];
export type ProductionEvent = {id?:string;type?:string;createdAt?:string;state?:string;payload?:Record<string,unknown>};

export function readinessIssues(value:unknown):ReadinessIssue[] {
  if(!Array.isArray(value))return [];
  return value.filter((issue):issue is ReadinessIssue=>issue && typeof issue==="object"
    && ["infrastructure","execution","validation"].includes(issue.category)
    && typeof issue.code==="string" && typeof issue.message==="string");
}

export class ProductionReadinessError extends Error {
  constructor(readonly issues:ReadinessIssue[]) {
    super(issues.map((issue)=>issue.message).join(" "));
  }
}

async function send(path:string,init?:RequestInit):Promise<Response> {
  const response=await fetch(`${baseUrl}${path}`,{
    ...init,cache:"no-store",headers:{...(!(init?.body instanceof FormData) && init?.body ? {"Content-Type":"application/json"} : {}),...init?.headers},
  });
  if(!response.ok) {
    const detail:unknown=await response.json().catch(()=>null);
    if(detail && typeof detail==="object" && "issues" in detail){
      const issues=readinessIssues(detail.issues);
      if(issues.length)throw new ProductionReadinessError(issues);
    }
    const message = detail && typeof detail==="object" && "detail" in detail ? detail.detail : undefined;
    throw new Error(typeof message==="string" ? message : `APVE respondió con el estado ${response.status}.`);
  }
  return response;
}

async function request<T>(path:string,init?:RequestInit):Promise<T> {
  const response=await send(path,init);
  if(response.status===204)return undefined as T;
  return await response.json() as T;
}
const json=(value:unknown)=>JSON.stringify(value);
const path=(id:string)=>`/api/v1/productions/${encodeURIComponent(id)}`;
const projectPath=(id:string)=>`/api/v1/projects/${encodeURIComponent(id)}`;

async function listProjects() {
  const projects:Project[]=[];
  const limit=100;
  for(let offset=0;;offset+=limit){
    const page=await request<Project[]>(`/api/v1/projects?limit=${limit}&offset=${offset}`);
    projects.push(...page);
    if(page.length<limit)return projects;
  }
}

export const api = {
  live:()=>request<{status:string}>("/health/live"),
  projects:listProjects,
  newProject:(body:{name:string;description?:string})=>request<Project>("/api/v1/projects",{method:"POST",body:json(body)}),
  projectConfig:(id:string)=>request<ProjectConfig>(`${projectPath(id)}/config`),
  saveProjectConfig:(id:string,body:Pick<ProjectConfig,"plan"|"draftVoiceProfileId"|"skin">&{expectedRevision:number})=>request<ProjectConfig>(`${projectPath(id)}/config`,{method:"PUT",body:json(body)}),
  deleteProject:(id:string)=>request<void>(projectPath(id),{method:"DELETE"}),
  projectTemplates:(id:string)=>request<ProjectTemplate[]>(`${projectPath(id)}/templates`),
  createProjectTemplate:(id:string,name:string,plan:CreativePlan)=>request<ProjectTemplate>(`${projectPath(id)}/templates`,{method:"POST",body:json({name,plan})}),
  saveProjectTemplate:(id:string,templateId:string,name:string,plan:CreativePlan,expectedRevision:number)=>request<ProjectTemplate>(`${projectPath(id)}/templates/${encodeURIComponent(templateId)}`,{method:"PUT",body:json({name,plan,expectedRevision})}),
  productions:(projectId:string)=>request<Production[]>(`/api/v1/productions?projectId=${encodeURIComponent(projectId)}`),
  production:(id:string)=>request<Production>(path(id)),
  creativeProviders:()=>request<CreativeProviders>("/api/v1/creative/providers"),
  disconnectChatGPT:()=>request<components["schemas"]["ChatGPTDisconnect"]>("/api/v1/creative/chatgpt/disconnect",{method:"POST"}),
  newProduction:(projectId:string,brief:NewBrief,plan?:CreativePlan,planOrigin?:"provided"|"reused"|"template",
    creative?:{narrativeProvider:NarrativeProvider;chatgptNarrative?:ChatGPTNarrativeSettings|undefined;codexSelection?:CodexModelSelection|undefined})=>
    request<Production>("/api/v1/productions",{method:"POST",body:json({projectId,brief,plan,planOrigin,...creative})}),
  plans:(id:string)=>request<Plan[]>(`${path(id)}/plans`),
  savePlan:(id:string,expectedVersion:number,plan:CreativePlan)=>request<Production>(`${path(id)}/plans`,{method:"POST",body:json({expectedVersion,plan})}),
  saveAudioSettings:(id:string,body:{expectedVersion:number;audioMode:"generated";voiceProfileId:string;plan?:CreativePlan})=>request<Production>(`${path(id)}/audio-settings`,{method:"PUT",body:json(body)}),
  start:(id:string,body:StartRequest,retry:boolean)=>request<Production>(`${path(id)}/${retry ? "retry" : "start"}`,{method:"POST",body:json(body)}),
  cancel:(id:string)=>request<Production>(`${path(id)}/cancel`,{method:"POST"}),
  saveExecutionPolicy:(id:string,body:components["schemas"]["ExecutionPolicyUpdate"])=>
    request<Production>(`${path(id)}/execution-policy`,{method:"PUT",body:json(body)}),
  artifacts:(id:string)=>request<Artifact[]>(`${path(id)}/artifacts`),
  voices:()=>request<Voice[]>("/api/v1/media/voices"),
  previewVoice:async(id:string,text:string)=>(await send(`/api/v1/media/voices/${encodeURIComponent(id)}/preview`,{method:"POST",body:json({text})})).blob(),
  resources:()=>request<ResourceManifest[]>("/api/v1/registry/resources"),
  templates:()=>request<Template[]>("/api/v1/registry/templates"),
  skills:()=>request<Skill[]>("/api/v1/registry/skills"),
  usage:()=>request<Usage>("/api/v1/analytics/usage"),
  importDataset:(file:File,title:string,source:string)=>{
    const inputs=new FormData();
    inputs.append("file",file);
    inputs.append("title",title);
    inputs.append("source",source);
    return request<Dataset>("/api/v1/analytics/datasets/import",{method:"POST",body:inputs});
  },
  alignment:(id:string)=>request<WordAlignment>(`${path(id)}/alignment`),
  subtitleReview:(id:string)=>request<SubtitleReview>(`${path(id)}/subtitle-review`),
  saveSubtitleReview:(id:string,body:{expectedRevision:number;executionVersion:number;captionTrack:CaptionTrack})=>request<SubtitleReview>(`${path(id)}/subtitle-review`,{method:"PUT",body:json(body)}),
  audio:(id:string)=>request<AudioManifest>(`${path(id)}/audio`),
  upload:(file:File,projectId:string)=>{
    const inputs=new FormData();
    inputs.append("file",file);
    inputs.append("project_id",projectId);
    return request<ArtifactReference>("/api/v1/media/uploads",{method:"POST",body:inputs});
  },
  events:(id:string)=>new EventSource(`${baseUrl}${path(id)}/events`),
  captions:(id:string)=>request<CaptionTrack>(`/api/v1/media/artifacts/${encodeURIComponent(id)}`),
  download:(id:string,attachment=false)=>`${baseUrl}/api/v1/media/artifacts/${encodeURIComponent(id)}${attachment ? "?download_file=true" : ""}`,
};
