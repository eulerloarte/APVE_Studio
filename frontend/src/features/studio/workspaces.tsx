"use client";

import {useState,type ReactNode} from "react";
import {useForm} from "react-hook-form";
import {zodResolver} from "@hookform/resolvers/zod";
import {useMutation,useQuery,useQueryClient} from "@tanstack/react-query";
import {z} from "zod";
import {ArrowRight,Check,Clapperboard,FileJson,FolderOpen,Library,Plus,Search,Trash2,X} from "lucide-react";
import {listDefinitions} from "@apve/component-registry/catalog";
import {listExamples} from "@apve/templates";
import {parseContract,typologies,type ChatGPTNarrativeSettings,type CodexModelSelection,type CreativePlan,type Typology} from "@apve/contracts";
import {api,type NewBrief,type Production,type Project,type ProjectTemplate} from "../../shared/api/client.js";
import {Button} from "../../shared/ui/button.js";
import {useDialogEscape} from "../../shared/hooks/use-dialog-key.js";
import {sceneNarration,templateReference} from "./render-plan.js";
import {readDatasetArray,readTemplateParameters,templateParameterFields,TemplateFields} from "./template-fields.js";
import {CreativeModelFields} from "./creative-model-fields.js";

type Notify=(message:string,error?:boolean)=>void;

export const modes:Record<NewBrief["mode"],string>={MANUAL:"Manual",TEMPLATE:"Plantilla",ASSISTED:"Asistido"};
export const policies={REVIEW_REQUIRED:"Revisión obligatoria",CONTINUOUS:"Ejecución continua"} as const;
const nicheLabels: Record<Typology,string>={
  "tecnico-consola":"Técnico de consola",
  "historia-tecnologica":"Historia tecnológica",
  "comparativa-negocios":"Comparativas de negocio",
  "analisis-y-guia":"Análisis y guía",
};
const projectSchema=z.object({name:z.string().trim().min(1,"Escribe un nombre.").max(120),description:z.string().trim().max(1000)});
const briefSchema=z.object({
  topic:z.string().trim().min(1,"Escribe un tema.").max(160),
  objective:z.string().trim().min(1,"Escribe un objetivo.").max(16384),audience:z.string().trim().min(1,"Indica la audiencia.").max(160),
  targetDurationSeconds:z.number().min(1).max(3600),language:z.string().min(2).max(12),mode:z.enum(["MANUAL","TEMPLATE","ASSISTED"]),
  executionPolicy:z.enum(["REVIEW_REQUIRED","CONTINUOUS"]),
  narrativeProvider:z.enum(["CODEX_SDK","CHATGPT"]).optional(),
  typologies:z.array(z.enum(typologies)),
  audioMode:z.enum(["none","generated","imported"]),voiceProfileId:z.string(),content:z.string().max(12000),
  additionalScript:z.string().max(16384),additionalDescription:z.string().max(16384),
  inputKind:z.enum(["prompt","script","description","dataset"]),templateId:z.string(),dataSource:z.string().trim().max(120),
}).superRefine((value,context)=>{
  if(value.mode==="TEMPLATE")return;
  if(value.objective.length>1024)context.addIssue({code:"custom",path:["objective"],message:"Introduce hasta 1024 caracteres."});
  if(!Number.isInteger(value.targetDurationSeconds) || value.targetDurationSeconds<60 || value.targetDurationSeconds>90)
    context.addIssue({code:"custom",path:["targetDurationSeconds"],message:"Introduce un entero entre 60 y 90."});
});
type FormBrief=z.infer<typeof briefSchema>;
export type TemplateSelection={id:string;plan:CreativePlan;projectTemplate?:ProjectTemplate};

function ProjectForm({notify,done}:{notify:Notify;done:()=>void}) {
  const client=useQueryClient();
  const {register,handleSubmit,formState:{errors}}=useForm({resolver:zodResolver(projectSchema),defaultValues:{name:"",description:""}});
  const create=useMutation({
    mutationFn:api.newProject,
    onSuccess:()=>{void client.invalidateQueries({queryKey:["projects"]});notify("Proyecto creado.");done();},
    onError:(error)=>notify(error.message,true),
  });
  return <form className="form-stack" onSubmit={handleSubmit((value)=>create.mutate({name:value.name,...(value.description ? {description:value.description} : {})}))}>
    <label className="form-field"><span>Nombre del proyecto</span><input autoFocus {...register("name")}/>{errors.name && <small>{errors.name.message}</small>}</label>
    <label className="form-field"><span>Descripción</span><textarea rows={4} {...register("description")}/></label>
    <Button variant="primary" type="submit" disabled={create.isPending}><FolderOpen size={17}/> Crear proyecto</Button>
  </form>;
}

const templateExamples=listExamples();

type BriefProps={
  plan:CreativePlan;notify:Notify;done:(production:Production,plan:CreativePlan|null)=>void;
  project:Project;selection:TemplateSelection|null;draftVoice:string|null;
};

function BriefForm({project,plan,notify,done,selection,draftVoice}:BriefProps) {
  const id=project.id;
  const client=useQueryClient();
  const voices=useQuery({queryKey:["voices"],queryFn:api.voices});
  const projectTemplates=useQuery({queryKey:["projectTemplates",id],queryFn:()=>api.projectTemplates(id)});
  const registryTemplates=useQuery({queryKey:["templates"],queryFn:api.templates});
  const [file,setFile]=useState<File|null>(null);
  const [datasetFile,setDatasetFile]=useState<File|null>(null);
  const [planAction,setPlanAction]=useState<"generate"|"reuse">("generate");
  const [fields,setFields]=useState<Record<string,string>|null>(null);
  const [templateData,setTemplateData]=useState("");
  const [tableTitle,setTableTitle]=useState("");
  const [chatgptSettings,setChatGPTSettings]=useState<ChatGPTNarrativeSettings>();
  const [codexSelection,setCodexSelection]=useState<CodexModelSelection>();
  const {register,handleSubmit,watch,getFieldState,setValue,formState:{errors}}=useForm<FormBrief>({
    resolver:zodResolver(briefSchema),defaultValues:{
      topic:selection ? "" : plan.title,objective:"Comunicar la historia",audience:"Público general",language:"es",
      targetDurationSeconds:selection ? Math.max(1,Math.min(3600,selection.plan.scenes.reduce((total,scene)=>total+scene.targetDurationSeconds,0))) : 75,
      mode:selection ? "TEMPLATE" : "MANUAL",executionPolicy:"REVIEW_REQUIRED",
      audioMode:!selection && (draftVoice || sceneNarration(plan)) ? "generated" : "none",
      voiceProfileId:draftVoice ?? "",content:"",inputKind:"prompt",templateId:selection?.id ?? "template.technology",
      dataSource:"",additionalScript:"",additionalDescription:"",typologies:[],
    },
  });
  const mode=watch("mode");
  const niches=watch("typologies");
  const providers=useQuery({queryKey:["creativeProviders"],queryFn:api.creativeProviders,enabled:mode==="ASSISTED"});
  const provider=watch("narrativeProvider") ?? providers.data?.defaults?.narrativeProvider ?? "CODEX_SDK";
  const audio=watch("audioMode");
  const input=watch("inputKind");
  const templateId=watch("templateId");
  const voiceId=watch("voiceProfileId");
  const content=watch("content");
  const additionalScript=watch("additionalScript");
  const additionalDescription=watch("additionalDescription");
  const builtin=registryTemplates.data?.find((item)=>item.id===templateId && item.templateProfile);
  const authored=(selection?.id===templateId ? selection.projectTemplate : undefined)
    ?? projectTemplates.data?.find((item)=>item.id===templateId);
  const template=templateReference(templateId,authored,builtin);
  const profile=authored?.profile ?? builtin?.templateProfile;
  const needsTable=profile?.acceptedInputs.includes("dataset") ?? false;
  const currentFields=fields ?? templateParameterFields(null,profile);
  const incompatible=mode==="TEMPLATE" && (!!additionalScript.trim() || !!additionalDescription.trim() || (input!=="dataset" && !!content.trim()));
  const defaultVoice=voices.data?.find((voice)=>voice.available!==false) ?? voices.data?.[0];
  const availableVoice=voices.data?.find((voice)=>voice.id===(voiceId || defaultVoice?.id) && voice.available!==false);
  const create=useMutation({
    mutationFn:async(value:FormBrief)=>{
      const templated=value.mode==="TEMPLATE";
      const reuse=value.mode==="MANUAL" || (value.mode==="ASSISTED" && planAction==="reuse");
      if(templated && incompatible)throw new Error("Quita la entrada incompatible o cambia explícitamente a Asistido.");
      if(templated && (!template || !profile))throw new Error(authored?.templateIssue ?? "Selecciona una versión parametrizable disponible.");
      const parameters=templated && profile ? readTemplateParameters(profile,currentFields,true) : undefined;
      if(value.audioMode==="imported" && !file)throw new Error("Selecciona un archivo de voz.");
      const voiceProfileId=value.voiceProfileId || defaultVoice?.id || "";
      if(value.audioMode==="generated" && !voiceProfileId)throw new Error("Selecciona un perfil de voz local.");
      const importedAudio=value.audioMode==="imported" && file ? await api.upload(file,id) : undefined;
      const content=value.content;
      const hasContent=!!content.trim();
      const usesDataset=templated ? needsTable : value.inputKind==="dataset";
      const tableText=templated ? templateData : value.content;
      if(templated && usesDataset && datasetFile && !tableTitle.trim())throw new Error("Indica un título para el dataset importado.");
      const datasets=usesDataset&&datasetFile
        ? [await api.importDataset(datasetFile,templated ? tableTitle.trim() : value.topic,value.dataSource || datasetFile.name)]
        : usesDataset&&tableText.trim()
          ? readDatasetArray(tableText)
          : undefined;
      if(templated && needsTable && datasets?.length!==1)throw new Error("Proporciona exactamente un dataset para los gráficos.");
      const valuePlan=reuse ? {
        ...plan,
        ...(datasets ? {datasets:[...(plan.datasets ?? []).filter((item)=>!datasets.some(({id})=>item.id===id)),...datasets]} : {}),
      } : null;
      const narrativeProvider=value.narrativeProvider ?? providers.data?.defaults?.narrativeProvider ?? "CODEX_SDK";
      const chatgptNarrative=narrativeProvider==="CHATGPT" ? chatgptSettings : undefined;
      const brief:NewBrief={
        schemaVersion:"1.0.0",topic:value.topic,objective:value.objective,audience:value.audience,language:value.language,mode:value.mode,
        audioMode:value.audioMode,targetDurationSeconds:value.targetDurationSeconds,
        ...(value.audioMode==="generated" && voiceProfileId ? {voiceProfileId} : {}),...(value.audioMode==="imported" && importedAudio ? {importedAudio} : {}),
        ...(!templated&&hasContent&&value.inputKind!=="dataset" ? {
          [{script:"script",prompt:"creativePrompt",description:"narrativeDescription"}[value.inputKind]]:content,
        } : {}),
        ...(!templated && value.inputKind!=="script" && value.additionalScript.trim() ? {script:value.additionalScript} : {}),
        ...(!templated && value.inputKind!=="description" && value.additionalDescription.trim() ? {narrativeDescription:value.additionalDescription} : {}),
        ...(datasets ? {datasets} : {}),
        ...(templated && template ? {template,templateParameters:parameters ?? {}} : {}),
        ...(value.mode==="ASSISTED" ? {
          executionPolicy:value.executionPolicy,
          ...(value.typologies.length ? {narrativeProfile:{typologies:value.typologies}} : {}),
        } : {}),
      };
      parseContract("production-brief",brief);
      const production=await api.newProduction(id,brief,valuePlan ?? undefined,valuePlan ? "reused" : undefined,
        value.mode==="ASSISTED" ? {narrativeProvider,chatgptNarrative,codexSelection} : undefined);
      return {production,valuePlan};
    },
    onSuccess:(result)=>{
      void client.invalidateQueries({queryKey:["productions"]});
      notify("Producción creada.");
      done(result.production,result.valuePlan);
    },
    onError:(error)=>notify(error.message,true),
  });
  return <form className="form-stack" onSubmit={handleSubmit((value)=>create.mutate(value))}>
    <p className="help-text">{project.name}</p>
    <label className="form-field"><span>Modo de producción</span><select {...register("mode",{onChange:(event)=>{
      if(event.target.value==="TEMPLATE" && !getFieldState("topic").isDirty)setValue("topic","");
    }})}>{Object.entries(modes).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
    {mode==="TEMPLATE" && <>
      <label className="form-field"><span>Plantilla</span><select value={templateId} {...register("templateId",{onChange:()=>{setFields(null);setDatasetFile(null);setTemplateData("");setTableTitle("");}})}>
        {registryTemplates.data?.filter((item)=>item.templateProfile).map((item)=><option key={item.id} value={item.id}>{item.description ?? item.id} · {item.version}</option>)}
        {projectTemplates.data?.map((item)=><option key={item.id} value={item.id}>{item.name} · revisión {item.revision}</option>)}
      </select></label>
      {authored?.templateIssue && <p className="form-error" role="alert">{authored.templateIssue}</p>}
      {incompatible && <div className="form-error" role="alert"><p>La entrada guardada requiere interpretación. Plantilla usa valores literales.</p>
        <Button type="button" onClick={()=>setValue("mode","ASSISTED")}>Cambiar a Asistido</Button>
        <Button type="button" onClick={()=>{setValue("content","");setValue("additionalScript","");setValue("additionalDescription","");}}>Quitar entrada incompatible</Button>
      </div>}
      {!incompatible && <Button type="button" onClick={()=>{setValue("mode","ASSISTED");setValue("inputKind","prompt");}}>Usar instrucciones en Asistido</Button>}
    </>}
    {mode==="ASSISTED" && <label className="form-field"><span>Política de ejecución</span><select {...register("executionPolicy")}>{Object.entries(policies).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>}
    {mode==="ASSISTED" && <label className="form-field"><span>Proveedor narrativo</span>
      <select value={provider} onChange={(event)=>setValue("narrativeProvider",event.currentTarget.value==="CHATGPT" ? "CHATGPT" : "CODEX_SDK")}>
        <option value="CODEX_SDK">Codex SDK</option>
        <option value="CHATGPT" disabled={!providers.data?.chatGPT?.enabled}>
          {providers.data?.chatGPT.enabled ? "ChatGPT" : "ChatGPT · conecta tu cuenta en Configuración"}
        </option>
      </select>
      <small>{planAction==="reuse" ? "Se reutiliza el plan abierto." : provider==="CHATGPT"
        ? "ChatGPT para narrativa · Codex SDK para composición" : "Codex SDK para narrativa y composición"}</small>
      {providers.data?.chatGPT?.message && <small>{providers.data.chatGPT.message}</small>}
    </label>}
    {mode==="ASSISTED" && planAction==="generate" && <>
      {provider==="CHATGPT" && <CreativeModelFields contract="chatgpt-narrative-settings"
        models={providers.data?.chatGPT.models ?? []} settings={chatgptSettings} change={setChatGPTSettings}/>}
      <CreativeModelFields contract="codex-model-selection" models={providers.data?.codex?.models ?? []}
        settings={codexSelection} change={setCodexSelection} defaultModel={providers.data?.defaults.model ?? undefined}/>
    </>}
    {mode==="ASSISTED" && <label className="form-field"><span>Plan inicial</span><select value={planAction} onChange={(event)=>setPlanAction(event.target.value==="reuse" ? "reuse" : "generate")}><option value="generate">Generar un plan nuevo</option><option value="reuse">Reutilizar el plan abierto</option></select></label>}
    {mode==="ASSISTED" && <details className="niche-select">
      <summary>Tipologías de nicho · {niches.length ? niches.map((type)=>nicheLabels[type]).join(", ") : "Automático"}</summary>
      <div role="group" aria-label="Tipologías de nicho">
        {typologies.map((type)=><label key={type}>
          <input type="checkbox" checked={niches.includes(type)} onChange={(event)=>{
            setValue("typologies",event.currentTarget.checked ? [...niches,type] : niches.filter((niche)=>niche!==type));
          }}/>
          {nicheLabels[type]}
        </label>)}
        {niches.length>0 && <Button type="button" onClick={()=>setValue("typologies",[])}>Usar automático</Button>}
      </div>
    </details>}
    <label className="form-field"><span>Tema</span><input {...register("topic")}/>{errors.topic && <small>{errors.topic.message}</small>}</label>
    <div className="form-columns">
      <label className="form-field"><span>Objetivo</span><input {...register("objective")}/>{mode==="TEMPLATE" && <small>Contexto del plan. Escribe los textos que deben aparecer en los campos de la plantilla.</small>}{errors.objective && <small>{errors.objective.message}</small>}</label>
      <label className="form-field"><span>Audiencia</span><input {...register("audience")}/>{errors.audience && <small>{errors.audience.message}</small>}</label>
    </div>
    <div className="form-columns">
      <label className="form-field"><span>Duración objetivo (s)</span><input type="number" min={mode==="TEMPLATE" ? 1 : 60} max={mode==="TEMPLATE" ? 3600 : 90} step={mode==="TEMPLATE" ? "any" : 1} {...register("targetDurationSeconds",{valueAsNumber:true})}/>{errors.targetDurationSeconds && <small>{errors.targetDurationSeconds.message}</small>}</label>
      <label className="form-field"><span>Idioma</span><select {...register("language")}><option value="es">Español</option><option value="es-PE">Español (Perú)</option></select></label>
    </div>
    <div className="form-columns">
      {mode!=="TEMPLATE" && <label className="form-field"><span>Entrada creativa</span><select {...register("inputKind")}><option value="prompt">Prompt</option><option value="script">Guion</option><option value="description">Descripción narrativa</option><option value="dataset">Datos estadísticos</option></select></label>}
      <label className="form-field"><span>Narración</span><select {...register("audioMode")}><option value="none">Sin narración</option><option value="generated">Voz local</option><option value="imported">Audio importado</option></select></label>
    </div>
    {mode!=="TEMPLATE" && <p className="help-text">{input==="prompt" ? "Indica qué quieres producir y qué mensaje debe comunicar el video." : input==="script" ? "Escribe el texto que dirá la narración." : input==="description" ? "Describe cómo quieres que se desarrolle el video." : "Usa datos estructurados para los gráficos e indicadores. Puedes escribir la narración de cada escena en Studio."}</p>}
    {(mode==="TEMPLATE" ? needsTable : input==="dataset") && <div className="form-columns">
      <label className="form-field"><span>Archivo JSON, CSV o XLSX</span><input type="file" accept=".json,.csv,.xlsx" onChange={(event)=>setDatasetFile(event.currentTarget.files?.item(0) ?? null)}/></label>
      <label className="form-field"><span>Fuente de los datos</span><input {...register("dataSource")}/></label>
    </div>}
    {mode!=="TEMPLATE" && (input!=="dataset" || !datasetFile) && <label className="form-field"><span>{input==="script" ? "Guion" : input==="dataset" ? "Conjuntos de datos (JSON)" : "Instrucciones creativas"}</span><textarea rows={4} {...register("content")}/></label>}
    {mode!=="TEMPLATE" && <details><summary>Entradas complementarias</summary>
      {input!=="script" && <label className="form-field"><span>Guion literal</span><textarea rows={3} {...register("additionalScript")}/></label>}
      {input!=="description" && <label className="form-field"><span>Descripción visual complementaria</span><textarea rows={3} {...register("additionalDescription")}/></label>}
    </details>}
    {mode==="TEMPLATE" && needsTable && datasetFile && <label className="form-field"><span>Título del dataset</span><input maxLength={120} value={tableTitle} onChange={(event)=>setTableTitle(event.target.value)}/><small>Para CSV y XLSX, indica la unidad en el encabezado, por ejemplo Energía [kWh].</small></label>}
    {mode==="TEMPLATE" && needsTable && !datasetFile && <label className="form-field"><span>Dataset (array JSON)</span><textarea rows={4} value={templateData} onChange={(event)=>setTemplateData(event.target.value)}/></label>}
    {mode==="TEMPLATE" && profile && <TemplateFields profile={profile} fields={currentFields} change={(key,text)=>setFields({...currentFields,[key]:text})}/>}
    {audio==="generated" && <label className="form-field"><span>Voz local</span><select {...register("voiceProfileId")}><option value="">{defaultVoice ? `Predeterminada · ${defaultVoice.label}` : "Seleccionar voz"}</option>{voices.data?.map((voice)=><option key={voice.id} value={voice.id}>{voice.label}{voice.available===false ? " · No disponible" : ""}</option>)}</select>{!availableVoice && <small>{voices.isPending ? "Cargando voces…" : voices.isError ? voices.error.message : "La voz seleccionada no está instalada en la API local."}</small>}</label>}
    {audio==="imported" && <label className="form-field"><span>Archivo de narración</span><input type="file" accept="audio/*,.wav,.mp3,.flac,.ogg,.m4a" onChange={(event)=>setFile(event.currentTarget.files?.item(0) ?? null)}/></label>}
    <div className="form-actions"><Button variant="primary" type="submit" disabled={create.isPending}><Clapperboard size={17}/> Crear producción</Button></div>
  </form>;
}

function WorkspaceDialog({title,close,children}:{title:string;close:()=>void;children:ReactNode}) {
  useDialogEscape(true,close);
  return <div className="dialog-shade" onClick={(event)=>{if(event.currentTarget===event.target)close();}}>
    <section className="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
      <header className="panel-header"><div><Plus size={17}/><h2 id="dialog-title">{title}</h2></div><Button variant="icon" aria-label="Cerrar" onClick={close}><X size={19}/></Button></header>
      <div className="dialog-body">{children}</div>
    </section>
  </div>;
}

export function ProductionDialog({close,done,...props}:BriefProps&{close:()=>void}) {
  return <WorkspaceDialog title="Nueva producción" close={close}>
    <BriefForm {...props} done={(production,selectedPlan)=>{close();done(production,selectedPlan);}}/>
  </WorkspaceDialog>;
}

export function ProjectCatalog({open,opening,notify}:{open:(project:Project)=>void;opening:boolean;notify:Notify}) {
  const query=useQuery({queryKey:["projects"],queryFn:api.projects});
  const client=useQueryClient();
  const [creating,setCreating]=useState(false);
  const [pending,setPending]=useState<Project|null>(null);
  const [filter,setFilter]=useState("");
  const close=()=>setPending(null);
  const remove=useMutation({
    mutationFn:async(project:Project)=>{await api.deleteProject(project.id);return project;},
    onSuccess:(project)=>{
      client.removeQueries({queryKey:["projectConfig",project.id]});
      client.removeQueries({queryKey:["projectTemplates",project.id]});
      client.removeQueries({queryKey:["productions",project.id]});
      client.setQueryData<Project[]>(["projects"],(items)=>items?.filter((item)=>item.id!==project.id));
      void client.invalidateQueries({queryKey:["projects"]});
      close();notify("Proyecto eliminado.");
    },
  });
  useDialogEscape(!!pending&&!remove.isPending,close);
  const search=filter.trim().toLowerCase();
  const projects=query.data?.filter((project)=>`${project.name} ${project.description}`.toLowerCase().includes(search));
  return <section className="library-view project-catalog">
    <div className="workspace-title"><div><h1>Catálogo de proyectos</h1><p>Elige un proyecto para abrirlo en Studio.</p></div><Button variant="primary" disabled={opening} onClick={()=>setCreating(true)}><Plus size={17}/> Nuevo proyecto</Button></div>
    {!!query.data?.length && <label className="search-box catalog-search"><Search size={18}/><input placeholder="Buscar proyectos" aria-label="Buscar proyectos" value={filter} onChange={(event)=>setFilter(event.currentTarget.value)}/></label>}
    {query.isError ? <div className="form-actions"><p role="alert" className="form-error">{query.error.message}</p><Button onClick={()=>void query.refetch()}>Reintentar</Button></div>
      : projects?.length ? <div className="resource-grid">{projects.map((project)=><article className="resource-card project-card" key={project.id}>
        <FolderOpen size={24} aria-hidden="true"/><div><h2>{project.name}</h2>{project.description && <p>{project.description}</p>}</div>
        <div className="form-actions"><Button disabled={opening} onClick={()=>open(project)}>Abrir proyecto <ArrowRight size={15}/></Button><Button variant="quiet" disabled={opening} onClick={()=>{remove.reset();setPending(project);}}><Trash2 size={15}/> Eliminar</Button></div>
      </article>)}</div>
      : <p className="help-text">{query.isPending ? "Cargando proyectos…" : search ? "Ningún proyecto coincide con la búsqueda." : "Todavía no hay proyectos."}</p>}
    {creating && <WorkspaceDialog title="Nuevo proyecto" close={()=>setCreating(false)}><ProjectForm notify={notify} done={()=>{setCreating(false);setFilter("");}}/></WorkspaceDialog>}
    {pending && <div className="dialog-shade"><section className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="delete-title" aria-describedby="delete-text">
      <header className="panel-header"><div><Trash2 size={17}/><h2 id="delete-title">Eliminar proyecto</h2></div></header>
      <div className="dialog-body form-stack"><p id="delete-text">Se eliminará «{pending.name}» junto con su configuración, plantillas y producciones.</p>
        {remove.isError && <p role="alert" className="form-error">{remove.error.message}</p>}
        <div className="form-actions"><Button autoFocus onClick={close} disabled={remove.isPending}>Cancelar</Button><Button variant="primary" onClick={()=>remove.mutate(pending)} disabled={remove.isPending}><Trash2 size={16}/> Eliminar proyecto</Button></div>
      </div>
    </section></div>}
  </section>;
}

export function ProductionList({projectId,queued,open,newProduction}:{projectId:string;queued:boolean;open:(production:Production)=>void;newProduction:()=>void}) {
  const query=useQuery({queryKey:["productions",projectId],queryFn:()=>api.productions(projectId),refetchInterval:queued ? 4000 : false});
  return <section className="library-view">
    <div className="workspace-title"><div><h1>{queued ? "Cola de render" : "Producciones"}</h1><p>{queued ? "Estado de los trabajos del proyecto." : "Abre una producción del proyecto para continuar en Studio."}</p></div>{!queued && <Button variant="primary" onClick={newProduction}><Plus size={17}/> Nueva producción</Button>}</div>
    {query.isError ? <p className="form-error">{query.error.message}</p>
      : query.data?.length ? <div className="production-list">{query.data.map((production)=><button key={production.id} type="button" onClick={()=>open(production)}><Clapperboard size={19}/><span>{production.brief.topic}</span><small>{production.brief.mode==="AUTOMATIC" ? "Automático · histórico" : modes[production.brief.mode]}</small><strong>{stateName(production.state)}</strong></button>)}</div>
      : <p className="help-text">{query.isPending ? "Cargando producciones…" : "Aún no hay producciones."}</p>}
  </section>;
}

export function stateName(state?:string) {
  const names:Record<string,string>={
    CREATED:"Borrador",PLAN_VALIDATED:"Plan validado",PLANNING:"Planificando",COMPILING:"Compilando",COMPILED:"Compilada",
    PREVIEW_RENDERING:"Renderizando preview",PREVIEW_READY:"Preview lista",QUALITY_CHECKING:"Validando preview",
    QUALITY_APPROVED:"Control de calidad aprobado",RENDERING:"Renderizando video",FINAL_VALIDATING:"Validando video",
    COMPLETED:"Completada",FAILED:"Fallida",CANCELLED:"Cancelada",
    WAITING_FOR_ASSET:"Falta un recurso",WAITING_FOR_AUTH:"Sesión de Codex requerida",WAITING_FOR_QUOTA:"Cuota de Codex",
    NEEDS_REPAIR:"Revisión pendiente",AUDIO_GENERATING:"Generando audio",AUDIO_ALIGNING:"Alineando narración",AUDIO_READY:"Audio listo",
  };
  return state ? names[state] ?? state : "Plan local";
}

export function RegistryView({view,load,projectId}:{view:"resources"|"templates"|"skills";load:(selection:TemplateSelection)=>void;projectId:string}) {
  const [filter,search]=useState("");
  const resources=useQuery({queryKey:["resources"],queryFn:api.resources,enabled:view==="resources"});
  const templates=useQuery({queryKey:["templates"],queryFn:api.templates,enabled:view==="templates"});
  const skills=useQuery({queryKey:["skills"],queryFn:api.skills,enabled:view==="skills"});
  const projectTemplates=useQuery({queryKey:["projectTemplates",projectId],queryFn:()=>api.projectTemplates(projectId),enabled:view==="templates"});
  const match=(value:string)=>value.toLowerCase().includes(filter.trim().toLowerCase());
  const local=resources.data===undefined ? listDefinitions().filter((item)=>!item.review).map((item)=>({id:item.id,version:item.version,description:item.label,capabilities:[item.family],propsSchema:item.schema})) : [];
  return <section className="library-view">
    <div className="workspace-title"><div><h1>{view==="resources" ? "Registro de recursos" : view==="templates" ? "Plantillas" : "Skills"}</h1></div><label className="search-box"><Search size={18}/><input placeholder="Buscar" aria-label="Buscar en el registro" value={filter} onChange={(event)=>search(event.currentTarget.value)}/></label></div>
    <div className="resource-grid">
      {view==="resources" && [...(resources.data ?? []),...local].filter((item)=>match(`${item.id} ${item.description}`)).map((item)=><article className="resource-card" key={`${item.id}@${item.version}`}>
        <Library size={23}/><h2>{item.description}</h2><p>{item.id} · {item.version}</p><p>{item.capabilities.join(" · ")}</p>
        {"licenseRef" in item && <p>{item.status} · {item.licenseRef}</p>}
        {"preview" in item && item.preview?.uri && /^https?:\/\//.test(item.preview.uri) && <Button asChild><a href={item.preview.uri} rel="noreferrer" target="_blank">Ver preview</a></Button>}
        <details><summary>Ver propiedades</summary><pre>{JSON.stringify(item.propsSchema,null,2)}</pre></details>
      </article>)}
      {view==="templates" && templateExamples.filter((item)=>match(item.plan.title)).map((item)=><article className="resource-card" key={item.id}>
        <Clapperboard size={23}/><h2>{item.plan.title}</h2><p>{item.plan.narrative}</p><p>Demostración · {item.plan.scenes.length} escenas{sceneNarration(item.plan) ? " · Con guion de ejemplo" : ""}</p><Button onClick={()=>load(item)}><FileJson size={15}/> Abrir en Studio</Button>
      </article>)}
      {view==="templates" && templates.data?.filter((item)=>!templateExamples.some((example)=>example.id===item.id)&&match(item.name ?? item.title ?? item.id)).map((item)=><article className="resource-card" key={`${item.id}@${item.version}`}><Clapperboard size={23}/><h2>{item.name ?? item.title ?? item.id}</h2><p>{item.description}</p>{item.plan && <Button onClick={()=>{if(item.plan)load({id:item.id,plan:item.plan});}}>Abrir en Studio</Button>}</article>)}
      {view==="skills" && skills.data?.filter((item)=>match(`${item.id} ${item.description}`)).map((item)=><article className="resource-card" key={item.id}><Check size={22}/><h2>{item.id}</h2><p>{item.version}</p><p>{item.description}</p></article>)}
    </div>
    {view==="templates" && <>
      <h2 className="dashboard-title">Plantillas del proyecto</h2>
      {projectTemplates.isError ? <p className="form-error">{projectTemplates.error.message}</p> : projectTemplates.data?.length ? <div className="resource-grid">
        {projectTemplates.data.filter((item)=>match(item.name)).map((item)=><article className="resource-card" key={item.id}><Clapperboard size={23}/><h3>{item.name}</h3><p>Revisión {item.revision} · {item.plan.scenes.length} escenas</p><Button onClick={()=>load({id:item.id,plan:item.plan,projectTemplate:item})}>Editar plantilla</Button></article>)}
      </div> : <p className="help-text">{projectTemplates.isPending ? "Cargando plantillas…" : "Guarda un plan como plantilla para reutilizarlo en este proyecto."}</p>}
    </>}
    {view==="skills" && !skills.data?.length && <p className="help-text">{skills.isPending ? "Consultando las skills…" : skills.isError ? skills.error.message : "Aún no hay skills disponibles."}</p>}
  </section>;
}

export function Analytics() {
  const usage=useQuery({queryKey:["usage"],queryFn:api.usage});
  return <section className="library-view"><div className="workspace-title"><div><h1>Analítica</h1><p>Uso del motor en todos los proyectos.</p></div></div>
    {usage.data ? <div className="resource-grid">
      {([["Producciones",usage.data.productions],["Tokens reportados",usage.data.totalTokens],["Llamadas creativas",usage.data.creativeCalls],["Llamadas sin medición",usage.data.callsWithUnknownUsage]] as const).map(([label,value])=>
        <article className="resource-card stat-card" key={label}><h2>{label}</h2><strong>{value ?? "Sin datos"}</strong></article>)}
    </div>:<p className={usage.isError ? "form-error" : "help-text"}>{usage.isError ? usage.error.message : "Cargando métricas…"}</p>}
  </section>;
}
