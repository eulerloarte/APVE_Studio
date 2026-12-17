"use client";

import {useCallback,useRef,useState,type CSSProperties} from "react";
import {useMutation,useQuery,useQueryClient} from "@tanstack/react-query";
import {Activity,ArrowLeft,Clapperboard,Download,Layers3,Library,Radio,Settings2,Sparkles,Square,Workflow} from "lucide-react";
import type {ChatGPTNarrativeSettings,CodexModelSelection,CreativePlan,ProductionEvent} from "@apve/contracts";
import {getExample} from "@apve/templates";
import {useObjectUrl} from "../../shared/hooks/use-object-url.js";
import {useAutosave} from "../../shared/hooks/use-autosave.js";
import {useProductionEvents,useServerPlanRefresh} from "../../shared/hooks/use-production-sync.js";
import {api,ProductionReadinessError,readinessIssues,type ExecutionPolicy,type Plan,type Production,type Project,type ProjectConfig,type ReadinessIssue,type StartRequest,type StudioSkin} from "../../shared/api/client.js";
import {Button} from "../../shared/ui/button.js";
import {EditorPreview,Inspector,SceneList} from "./editor.js";
import {useSubtitleReview} from "./scene-narration.js";
import {Analytics,modes,policies,ProductionDialog,ProductionList,ProjectCatalog,RegistryView,stateName,type TemplateSelection} from "./workspaces.js";
import {briefForRender,sceneNarration} from "./render-plan.js";
import {accentInk,defaultSkin,Settings,TemplateDialog} from "./project-tools.js";
import {starterPlan} from "./starter.js";
import {studioStore} from "./store.js";
import {CreativeModelFields} from "./creative-model-fields.js";

const navigation=[
  {id:"studio",title:"Studio",icon:Clapperboard},{id:"productions",title:"Producciones",icon:Layers3},
  {id:"resources",title:"Recursos",icon:Library},{id:"templates",title:"Plantillas",icon:Workflow},{id:"skills",title:"Skills",icon:Sparkles},
  {id:"queue",title:"Cola",icon:Radio},{id:"analytics",title:"Analítica",icon:Activity},{id:"settings",title:"Configuración",icon:Settings2},
] as const;
const resumable=new Set(["FAILED","WAITING_FOR_AUTH","WAITING_FOR_QUOTA","WAITING_FOR_ASSET","NEEDS_REPAIR"]);
const running=new Set(["PLANNING","COMPILING","COMPILED","PREVIEW_RENDERING","PREVIEW_READY","QUALITY_CHECKING","QUALITY_APPROVED","RENDERING","FINAL_VALIDATING","AUDIO_GENERATING","AUDIO_ALIGNING","AUDIO_READY"]);
const renderStages:Record<string,string>={
  PLANNING:"la planificación",AUDIO_GENERATING:"la generación de voz",AUDIO_ALIGNING:"la alineación de voz y subtítulos",
  COMPILING:"la compilación",PREVIEW_RENDERING:"el render de la vista previa",QUALITY_CHECKING:"la validación de la vista previa",
  RENDERING:"el render del video",FINAL_VALIDATING:"la validación del video",
};
const renderDiagnostics:Record<string,string>={
  TRANSITION_BOUNDS:"La transición supera la duración que el compilador asignó a una escena.",
  AUDIO_SCENE_MISSING:"Faltan tiempos de narración para una escena.",
  AUDIO_SCENE_FRAMES:"La narración de una escena no ocupa un intervalo de audio válido.",
};
const readinessLabels={infrastructure:"Infraestructura",execution:"Ejecución",validation:"Datos de producción"} as const;
const originLabels={provided:"Plan proporcionado o editado",reused:"Plan reutilizado",template:"Plan de plantilla",assisted:"Plan generado con Codex"} as const;
const reviewRequired=(item:Production)=>item.brief.mode==="ASSISTED" &&
  (item.brief.executionPolicy ?? (item.workflowVersion==="1.0.0" ? "CONTINUOUS" : "REVIEW_REQUIRED"))==="REVIEW_REQUIRED";
type OpenProject={project:Project;snapshot:ProjectConfig};
type Notify=(text:string,error?:boolean)=>void;
type NarrationRequest={sceneId:string;text:string;voiceId:string};
type InspectorEdit={productionId:string|null;plan:CreativePlan;planChanged:boolean;voiceId:string|undefined;baseline:number};

export function Studio() {
  const [active,setActive]=useState<OpenProject|null>(null);
  const [message,setMessage]=useState<{text:string;error:boolean}|null>(null);
  const client=useQueryClient();
  const notify=useCallback<Notify>((text,error=false)=>setMessage({text,error}),[]);
  const ready=useQuery({queryKey:["live"],queryFn:api.live,refetchInterval:20_000});
  const openProject=useMutation({
    mutationFn:async(project:Project)=>({project,snapshot:await api.projectConfig(project.id)}),
    onSuccess:({project,snapshot})=>{
      client.setQueryData(["projectConfig",project.id],snapshot);
      setMessage(null);setActive({project,snapshot});
    },
    onError:(error)=>notify(error.message,true),
  });
  return <>
    {active ? <ProjectWorkspace key={active.project.id} {...active} online={ready.isSuccess} notify={notify} exit={()=>{setActive(null);setMessage(null);}}/> :
      <div className="app-shell catalog-shell">
        <StudioHeader online={ready.isSuccess}/>
        <main className="main-view"><ProjectCatalog open={(project)=>openProject.mutate(project)} opening={openProject.isPending} notify={notify}/></main>
      </div>}
    {message && <div className={`toast ${message.error ? "error" : ""}`} role={message.error ? "alert" : "status"}><span>{message.text}</span><button type="button" aria-label="Descartar mensaje" onClick={()=>setMessage(null)}>×</button></div>}
  </>;
}

function StudioHeader({online,project,planTitle,exit}:{online:boolean;project?:Project;planTitle?:string;exit?:()=>void}) {
  return <header className="topbar">
    <div className="brand"><span className="brand-mark"><Clapperboard size={22}/></span><strong>APVE <span>Studio</span></strong><span className="brand-divider"/><span className="generator-label">Generator</span></div>
    {project && <div className="project-crumb"><span>{project.name}</span><span>/</span><strong>{planTitle}</strong></div>}
    <div className="top-actions"><span className="connection" title={online ? "La API local responde" : "La API local no responde"}><i className={online ? "online" : ""}/>{online ? "API activa" : "Sin conexión"}</span>{exit && <Button onClick={exit}><ArrowLeft size={16}/> Cambiar proyecto</Button>}</div>
  </header>;
}

function ProjectWorkspace({project,snapshot,online,notify,exit}:OpenProject&{online:boolean;notify:Notify;exit:()=>void}) {
  const [useStudio]=useState(()=>studioStore(snapshot.plan ?? starterPlan));
  const {view,setView,sceneId,select,inspector,inspect,plan,dirty,baseline,productionId,markSaved,editScene,removeScene,addScene,replace}=useStudio();
  const [dialog,setDialog]=useState(false);
  const [skin,setSkin]=useState<StudioSkin|null>(snapshot.skin);
  const [selection,setSelection]=useState<TemplateSelection|null>(null);
  const [editingTemplate,setEditingTemplate]=useState(false);
  const [voiceChoice,setVoiceChoice]=useState<{productionId:string|null;id:string}|null>(null);
  const desiredVoice=useRef(voiceChoice);
  const [clip,setClip]=useState<(NarrationRequest&{blob:Blob;id:number;productionId:string|null})|null>(null);
  const clipUrl=useObjectUrl(clip?.blob ?? null);
  const [events,setEvents]=useState<ProductionEvent[]>([]);
  const [readiness,setReadiness]=useState<ReadinessIssue[]>([]);
  const [planOrigin,setPlanOrigin]=useState<{id:string;version:number;origin:Plan["origin"]}|null>(null);
  const [narrativeDraft,setNarrativeDraft]=useState<{id:string;settings:ChatGPTNarrativeSettings}|null>(null);
  const [codexDraft,setCodexDraft]=useState<{id:string;settings:CodexModelSelection}|null>(null);
  const client=useQueryClient();
  const close=useCallback(()=>setDialog(false),[]);
  const projectId=project.id;
  const config=useQuery({queryKey:["projectConfig",projectId],queryFn:()=>api.projectConfig(projectId),initialData:snapshot,staleTime:Infinity});
  const approvedResources=useQuery({queryKey:["resources"],queryFn:api.resources,enabled:online});
  const production=useQuery({queryKey:["production",productionId],queryFn:()=>api.production(productionId ?? ""),enabled:!!productionId,refetchInterval:5000});
  const creativeSettings=production.data?.brief.creativeSettings;
  const creativeProviders=useQuery({queryKey:["creativeProviders"],queryFn:api.creativeProviders,
    enabled:view==="studio" && !!creativeSettings});
  const voices=useQuery({queryKey:["voices"],queryFn:api.voices,enabled:view==="studio"});
  const draftVoice=config.data.draftVoiceProfileId;
  const outputMode=productionId ? production.data?.brief.audioMode : draftVoice || sceneNarration(plan) ? "generated" : "none";
  const savedVoiceId=outputMode==="generated" ? (productionId ? production.data?.brief.voiceProfileId : draftVoice) : undefined;
  const voiceId=voiceChoice?.productionId===productionId ? voiceChoice.id : savedVoiceId ?? "";
  const availableVoice=voices.data?.some((voice)=>voice.id===voiceId&&voice.available!==false) ?? false;
  const isRunning=running.has(production.data?.state ?? "");
  const subtitleReview=useSubtitleReview(productionId,inspector==="Audio"&&view==="studio"&&production.data?.state==="COMPLETED");
  const planAutosave=useAutosave<InspectorEdit>(async(edit)=>{
    const id=edit.productionId;
    const current=useStudio.getState();
    const snapshotPlan=edit.planChanged ? edit.plan : undefined;
    if(id){
      const key=["production",id];
      await client.cancelQueries({queryKey:key,exact:true});
      const item=client.getQueryData<Production>(key);
      if(!item)throw new Error("Aún no se cargó la versión de la producción.");
      if(edit.planChanged && item.planVersion>Math.max(edit.baseline,current.baseline))throw new Error("La producción cambió en otra sesión. Vuelve a abrirla antes de editar.");
      const changeVoice=edit.voiceId && (item.brief.audioMode!=="generated" || item.brief.voiceProfileId!==edit.voiceId);
      const updated=changeVoice && edit.voiceId ? await api.saveAudioSettings(id,{expectedVersion:item.version,audioMode:"generated",voiceProfileId:edit.voiceId,...(snapshotPlan ? {plan:snapshotPlan} : {})})
        : snapshotPlan ? await api.savePlan(id,item.version,snapshotPlan) : item;
      client.setQueryData(key,updated);
      void client.invalidateQueries({queryKey:["productions",projectId]});
      if(snapshotPlan && useStudio.getState().productionId===id)markSaved(updated.planVersion,snapshotPlan);
      return;
    }
    const key=["projectConfig",projectId];
    const previous=client.getQueryData<ProjectConfig>(key) ?? config.data;
    const updated=await api.saveProjectConfig(projectId,{
      expectedRevision:previous.revision,plan:snapshotPlan ?? previous.plan,skin:previous.skin,
      draftVoiceProfileId:edit.voiceId ?? previous.draftVoiceProfileId ?? null,
    });
    client.setQueryData(key,updated);
    if(snapshotPlan && !useStudio.getState().productionId)markSaved(current.baseline,snapshotPlan);
  });
  const scheduleSave=()=>{
    const current=useStudio.getState();
    const desired=desiredVoice.current;
    planAutosave.enqueue({productionId:current.productionId,plan:current.plan,planChanged:current.dirty,baseline:current.baseline,
      voiceId:desired?.productionId===current.productionId ? desired.id : undefined});
  };
  const chooseVoice=(id:string)=>{
    const desired={productionId:useStudio.getState().productionId,id};
    desiredVoice.current=desired;setVoiceChoice(desired);scheduleSave();
  };
  const flush=async()=>{
    if(await planAutosave.flush() && await subtitleReview.flush())return;
    throw new Error("Hay cambios del Inspector sin guardar. Revisa el mensaje del editor.");
  };
  const saveAppearance=useMutation({
    mutationFn:async()=>{
      await flush();
      const previous=client.getQueryData<ProjectConfig>(["projectConfig",projectId]) ?? config.data;
      return api.saveProjectConfig(projectId,{expectedRevision:previous.revision,plan:previous.plan,draftVoiceProfileId:previous.draftVoiceProfileId ?? null,skin});
    },
    onSuccess:(updated)=>{client.setQueryData(["projectConfig",projectId],updated);notify("Apariencia guardada.");},
    onError:(error)=>notify(error.message,true),
  });
  const artifacts=useQuery({
    queryKey:["artifacts",productionId,production.data?.version],
    queryFn:()=>api.artifacts(productionId ?? ""),
    enabled:!!productionId,
    refetchInterval:isRunning ? 5000 : false,
  });
  const previews=artifacts.data?.filter((item)=>item.kind==="preview"||item.uri.endsWith("/preview.mp4"));
  const finals=artifacts.data?.filter((item)=>item.kind==="final"||item.uri.endsWith("/final.mp4"));
  const lastPreview=previews?.at(-1);
  const finalArtifact=finals?.at(-1);

  const receiveEvent=useCallback((event:ProductionEvent)=>{
    setEvents((items)=>items.some((item)=>item.id===event.id) ? items : [...items.filter((item)=>item.productionId===event.productionId),event].slice(-24));
    void client.invalidateQueries({queryKey:["production",productionId]});
    void client.invalidateQueries({queryKey:["artifacts",productionId]});
    void client.invalidateQueries({queryKey:["audio",productionId]});
    void client.invalidateQueries({queryKey:["alignment",productionId]});
    void client.invalidateQueries({queryKey:["productions"]});
  },[client,productionId]);
  useProductionEvents(productionId,receiveEvent);
  const openProduction=useMutation({
    mutationFn:async(item:Production)=>{await flush();return {item,plans:await api.plans(item.id)};},
    onSuccess:({item,plans})=>{
      const newest=[...plans].sort((a,b)=>b.version-a.version)[0];
      setReadiness([]);
      if(newest)setPlanOrigin({id:item.id,version:newest.version,origin:newest.origin});
      client.setQueryData(["production",item.id],item);
      setSelection(null);
      const template=item.brief.template ? getExample(item.brief.template.componentId) : undefined;
      const preset=template?.version===item.brief.template?.version ? template?.plan : undefined;
      replace(newest?.plan ?? preset ?? starterPlan,newest?.version ?? item.planVersion,item.id);
    },
    onError:(error)=>notify(error.message,true),
  });
  const previewNarration=useMutation({
    mutationFn:async(request:NarrationRequest&{productionId:string|null})=>({...request,blob:await api.previewVoice(request.voiceId,request.text)}),
    onSuccess:(result)=>{
      const current=useStudio.getState();
      const target=current.plan.scenes.find((scene)=>scene.id===result.sceneId);
      if(current.view==="studio" && current.productionId===result.productionId && current.sceneId===result.sceneId && target?.narration?.trim()===result.text){
        setClip((previous)=>({...result,id:(previous?.id ?? 0)+1}));
      }
    },
    onError:(error)=>notify(error.message,true),
  });
  const action=useMutation({
    mutationFn:async(key:StartRequest["action"]|"cancel"|"attach")=>{
      setReadiness([]);
      if(key==="cancel"){
        if(!productionId)throw new Error("No hay una producción en ejecución.");
        return api.cancel(productionId);
      }
      await flush();
      const editor=useStudio.getState();
      let item=editor.productionId ? client.getQueryData<Production>(["production",editor.productionId]) : undefined;
      if(editor.productionId && !item)throw new Error("Aún no se cargó la producción.");
      if(!item){
        const projectConfig=client.getQueryData<ProjectConfig>(["projectConfig",projectId]) ?? config.data;
        const voice=projectConfig.draftVoiceProfileId;
        const profiles=voice || sceneNarration(editor.plan) ? await client.fetchQuery({queryKey:["voices"],queryFn:api.voices,staleTime:20_000}) : [];
        const brief=briefForRender(editor.plan,voice,profiles);
        item=await api.newProduction(projectId,brief,editor.plan,"reused");
        client.setQueryData(["production",item.id],item);
        replace(editor.plan,item.planVersion,item.id);
        setPlanOrigin({id:item.id,version:item.planVersion,origin:"reused"});
        select(editor.sceneId);inspect(editor.inspector);setSelection(null);
        void client.invalidateQueries({queryKey:["productions",projectId]});
      }else if(key==="attach"){
        item=await api.savePlan(item.id,item.version,editor.plan);
        markSaved(item.planVersion,editor.plan);
        setPlanOrigin({id:item.id,version:item.planVersion,origin:"provided"});
        return item;
      }
      if(key==="attach")return item;
      if(key!=="generate" && useStudio.getState().baseline!==item.planVersion)
        throw new Error("Espera a que Studio cargue la versión vigente del plan.");
      return api.start(item.id,{action:key,expectedVersion:item.version,
        ...(key==="generate" ? {} : {expectedPlanVersion:item.planVersion}),
        ...(key==="generate" && narrativeDraft?.id===item.id ? {chatgptNarrative:narrativeDraft.settings} : {}),
        ...(key==="generate" && codexDraft?.id===item.id ? {codexSelection:codexDraft.settings} : {}),
      },resumable.has(item.state));
    },
    onSuccess:(result,key)=>{
      if(key==="generate"){setNarrativeDraft(null);setCodexDraft(null);}
      client.setQueryData(["production",result.id],result);
      void client.invalidateQueries({queryKey:["productions",projectId]});
      if(result.state==="CANCELLED")notify(stateName(result.state));
    },
    onError:(error)=>{
      if(error instanceof ProductionReadinessError)setReadiness(error.issues);
      else notify(error.message,true);
    },
  });

  const policy=useMutation({
    mutationFn:async(executionPolicy:ExecutionPolicy)=>{
      await flush();
      const item=client.getQueryData<Production>(["production",productionId]);
      if(!item)throw new Error("Aún no se cargó la producción.");
      return api.saveExecutionPolicy(item.id,{expectedVersion:item.version,executionPolicy});
    },
    onSuccess:(item)=>{
      client.setQueryData(["production",item.id],item);
      void client.invalidateQueries({queryKey:["productions",projectId]});
      setReadiness([]);
    },
    onError:(error)=>notify(error.message,true),
  });

  const refreshPlan=useCallback(async()=>{
    if(!productionId||dirty||!production.data||production.data.planVersion<=baseline)return;
    try {
      const plans=await api.plans(productionId);
      const next=[...plans].sort((a,b)=>b.version-a.version)[0];
      const current=useStudio.getState();
      if(next && current.productionId===productionId && !current.dirty && next.version>current.baseline){
        replace(next.plan,next.version,productionId);
        setPlanOrigin({id:productionId,version:next.version,origin:next.origin});
      }
    }catch(error){notify(error instanceof Error ? error.message : "No se pudo cargar el plan.",true);}
  },[productionId,dirty,production.data,baseline,replace,notify,useStudio]);
  useServerPlanRefresh(refreshPlan);

  const scene=plan.scenes.find((item)=>item.id===sceneId) ?? plan.scenes[0];
  const duration=plan.scenes.reduce((total,item)=>total+item.targetDurationSeconds,0);
  const state=production.data?.state;
  const item=productionId ? production.data : undefined;
  const editableState=state==="CREATED" || state==="PLAN_VALIDATED" || resumable.has(state ?? "");
  const hasPlan=!productionId || !!item?.planVersion;
  const editable=!action.isPending && !policy.isPending && hasPlan && (!productionId || editableState);
  const requireReview=!!item && reviewRequired(item);
  const canGenerate=!!item && editableState && (item.brief.mode==="ASSISTED" || item.brief.mode==="AUTOMATIC" ||
    (item.brief.mode==="TEMPLATE" && !hasPlan && !!item.brief.template && !!getExample(item.brief.template.componentId)));
  const mode=item?.brief.mode ?? (selection ? "TEMPLATE" : "MANUAL");
  const origin=planOrigin?.id===productionId && planOrigin.version===baseline ? planOrigin.origin : null;
  const voiceStatus=voices.isPending ? "Consultando voces locales…" : voices.isError ? voices.error.message : undefined;
  const saveStatus=planAutosave.status==="saving" || planAutosave.status==="pending" ? "Guardando cambios…" : planAutosave.status==="saved" ? "Cambios guardados" : null;
  const voiceLabel=voices.data?.find((voice)=>voice.id===savedVoiceId)?.label ?? savedVoiceId;
  const outputLabel=outputMode==="imported" ? "Audio importado" : outputMode==="generated" ? voiceLabel || "Voz local" : "Sin narración configurada";
  const audition=clip && clipUrl && clip.productionId===productionId && clip.sceneId===scene?.id && clip.text===scene.narration?.trim() && clip.voiceId===voiceId
    ? {id:clip.id,sceneId:clip.sceneId,src:clipUrl} : undefined;
  const prepareNarration=()=>{
    const text=scene?.narration?.trim();
    if(!scene||!text||!availableVoice||audition||previewNarration.isError)return false;
    if(!previewNarration.isPending)previewNarration.mutate({sceneId:scene.id,text,voiceId,productionId});
    return true;
  };
  const sceneStart=plan.scenes.slice(0,Math.max(0,plan.scenes.findIndex((item)=>item.id===scene?.id)))
    .reduce((total,item)=>total+Math.round(item.targetDurationSeconds*1e6),0);
  const history=events.filter((item)=>item.productionId===productionId && item.executionVersion===(production.data?.executionVersion ?? 1));
  const latest=history.at(-1);
  const blocked=readiness.length ? readiness : latest?.type==="production.readiness_blocked" && state==="PLAN_VALIDATED"
    ? readinessIssues(latest.payload?.issues) : [];
  const failure=state==="FAILED" ? history.findLast((item)=>item.payload?.state===state && Array.isArray(item.payload.diagnostics))?.payload : undefined;
  const failedStage=typeof failure?.previousState==="string" ? renderStages[failure.previousState] : undefined;
  const codes=Array.isArray(failure?.diagnostics) ? failure.diagnostics.filter((value):value is string=>typeof value==="string") : [];
  const failureMessage=codes.flatMap((code)=>renderDiagnostics[code] ? [renderDiagnostics[code]] : []).join(" ");
  const afterSave=(next:()=>void)=>{void flush().then(next,(error:Error)=>notify(error.message,true));};
  const edit=(update:(scene:CreativePlan["scenes"][number])=>CreativePlan["scenes"][number])=>{
    if(!scene||!editable)return;
    editScene(scene.id,update);scheduleSave();
  };
  const changeNarration=(text:string)=>{
    if(outputMode==="generated" && voiceId)desiredVoice.current={productionId,id:voiceId};
    edit((prior)=>{
      if(text)return {...prior,narration:text};
      const next={...prior};delete next.narration;return next;
    });
  };
  const theme=skin ?? defaultSkin;
  const chooseTemplate=(next:TemplateSelection)=>afterSave(()=>{setSelection(next);replace(next.plan);});
  const leave=()=>{
    void flush().then(exit,()=>{
      if(window.confirm("Hay cambios sin guardar. ¿Volver al catálogo?"))exit();
    });
  };
  return <div className="app-shell" data-skin={theme.preset} style={{"--accent":theme.accent,"--accent-ink":accentInk(theme.accent)} as CSSProperties}>
    <StudioHeader online={online} project={project} planTitle={plan.title} exit={leave}/>
    <aside className="navigation" aria-label="Navegación principal">
      <nav>{navigation.map(({id,title,icon:Icon})=><button key={id} type="button" aria-current={view===id ? "page" : undefined} title={title} onClick={()=>setView(id)}><Icon size={19}/><span>{title}</span></button>)}</nav>
    </aside>
    <main className="main-view">
      {view==="studio" && scene && <>
        <div className="workbar">
          <div className="work-title"><span className="path-label">PRODUCCIÓN</span><h1>{hasPlan ? plan.title : item?.brief.topic}</h1><span className="production-state" data-state={state}>{stateName(state)}</span></div>
          <div className="work-actions">
            {!productionId && <Button onClick={()=>afterSave(()=>setEditingTemplate(true))}><Workflow size={16}/> {selection?.projectTemplate ? "Guardar revisión" : "Guardar como plantilla"}</Button>}
            {(state==="COMPLETED"||state==="CANCELLED") && <Button onClick={()=>afterSave(()=>{replace(plan);select(scene.id);inspect(inspector);})}>Editar como borrador</Button>}
            {finalArtifact && state==="COMPLETED" && <Button asChild><a href={api.download(finalArtifact.id,true)} download><Download size={16}/> Descargar MP4</a></Button>}
            {isRunning && <Button onClick={()=>action.mutate("cancel")} disabled={action.isPending}><Square size={15}/> Cancelar</Button>}
            {canGenerate && <Button variant={hasPlan ? "secondary" : "primary"} onClick={()=>action.mutate("generate")} disabled={action.isPending || policy.isPending}><Sparkles size={16}/> Generar un plan nuevo</Button>}
            {item?.brief.mode==="MANUAL" && !hasPlan && editableState && <Button onClick={()=>action.mutate("attach")} disabled={action.isPending}>Reutilizar el borrador abierto</Button>}
            {hasPlan && (!productionId || editableState) && <Button variant="primary" onClick={()=>{
              if(!productionId && selection)afterSave(()=>setDialog(true));
              else action.mutate(requireReview ? "approve" : "render");
            }} disabled={action.isPending || policy.isPending || (!!item && item.planVersion!==baseline)}><Clapperboard size={17}/>{
              !productionId && selection ? "Configurar producción de plantilla" :
              requireReview ? "Aprobar plan y renderizar" : "Renderizar plan vigente"
            }</Button>}
          </div>
        </div>
        {selection && !productionId && <p className="help-text">Vista de la plantilla guardada. Introduce contenido nuevo al configurar la producción.</p>}
        <div className="workbar">
          <div className="work-title">
            <span>{mode==="AUTOMATIC" ? "Automático · histórico" : modes[mode]}</span>
            {origin && <span>{origin==="assisted" && item?.brief.creativeSettings?.narrativeProvider==="CHATGPT" ? "Plan generado en modo Asistido" : originLabels[origin]} · v{baseline}</span>}
            {item?.brief.template && <span>{item.brief.template.componentId} · {item.brief.template.version}</span>}
          </div>
          {item?.brief.mode==="ASSISTED" && <label className="form-field"><span>Política de ejecución</span><select value={requireReview ? "REVIEW_REQUIRED" : "CONTINUOUS"} disabled={!editableState || action.isPending || policy.isPending}
            onChange={(event)=>policy.mutate(event.target.value==="CONTINUOUS" ? "CONTINUOUS" : "REVIEW_REQUIRED")}>{Object.entries(policies).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
          {canGenerate && item && creativeSettings && <>
            {creativeSettings.narrativeProvider==="CHATGPT" && <CreativeModelFields contract="chatgpt-narrative-settings"
              models={creativeProviders.data?.chatGPT.models ?? []}
              settings={narrativeDraft?.id===item.id ? narrativeDraft.settings : creativeSettings.chatgptNarrative}
              change={(settings)=>setNarrativeDraft({id:item.id,settings})} disabled={action.isPending || policy.isPending}/>}
            <CreativeModelFields contract="codex-model-selection" models={creativeProviders.data?.codex?.models ?? []}
              settings={codexDraft?.id===item.id ? codexDraft.settings : creativeSettings.codexSelection}
              change={(settings)=>setCodexDraft({id:item.id,settings})} disabled={action.isPending || policy.isPending}
              defaultModel={creativeSettings.model}/>
          </>}
        </div>
        {blocked.length>0 && <div className="render-error" role="alert"><strong>La producción no puede iniciar esta etapa</strong>
          <ul>{blocked.map(({category,code,message})=><li key={`${code}:${message}`}><b>{readinessLabels[category]}</b> · {message}</li>)}</ul>
        </div>}
        {codes.length>0 && <div className="render-error" role="alert"><strong>{failedStage ? `Falló el render durante ${failedStage}` : "Falló el render"}</strong>{failureMessage && <span>{failureMessage}</span>}<code>{codes.join(" · ")}</code></div>}
        {!hasPlan && <p className="help-text">{isRunning ? "El plan se abrirá en Studio cuando esté validado." : "La producción se guardó como borrador. Todavía no tiene un plan vigente."}</p>}
        {(hasPlan || item?.brief.mode==="MANUAL") && <div className="editor-grid">
          <SceneList scenes={plan.scenes} selected={sceneId} select={select} add={()=>{addScene();scheduleSave();}} remove={()=>{removeScene(scene.id);scheduleSave();}} editable={editable}/>
          <EditorPreview plan={plan} selected={sceneId} select={select} duration={duration} approvedResources={approvedResources.data} prepareNarration={prepareNarration} preparingNarration={previewNarration.isPending}
            {...(lastPreview ? {savedPreview:api.download(lastPreview.id)} : {})} {...(audition ? {audition} : {})}/>
          <Inspector key={scene.id} scene={scene} tab={inspector} inspect={inspect} patch={edit} changeNarration={changeNarration}
            productionId={productionId} brief={production.data?.brief} datasets={plan.datasets ?? []} approvedResources={approvedResources.data} editable={editable}
            saveStatus={saveStatus} saveError={planAutosave.error} review={subtitleReview.controls}
            range={{start:sceneStart,end:sceneStart+Math.round(scene.targetDurationSeconds*1e6)}}
            voice={{voices:voices.data ?? [],voiceId,outputLabel,status:voiceStatus,choose:chooseVoice}}/>
        </div>}
        {history.length>0 && <details className="production-history"><summary>Historial de producción</summary><ol>
          {history.map((item)=><li key={item.id}><time dateTime={item.createdAt}>{new Intl.DateTimeFormat("es-PE",{timeStyle:"medium"}).format(new Date(item.createdAt))}</time><span>{stateName(String(item.payload?.state ?? item.type))}</span></li>)}
        </ol></details>}
      </>}
      {(view==="queue"||view==="productions") && <ProductionList projectId={projectId} queued={view==="queue"} open={(item)=>openProduction.mutate(item)} newProduction={()=>afterSave(()=>setDialog(true))}/>}
      {(view==="resources"||view==="templates"||view==="skills") && <RegistryView key={view} view={view} load={chooseTemplate} projectId={projectId}/>}
      {view==="analytics" && <Analytics/>}
      {view==="settings" && <Settings online={online} project={project} skin={theme} change={setSkin} save={()=>saveAppearance.mutate()} busy={saveAppearance.isPending}/>}
    </main>
    {dialog && <ProductionDialog close={close} notify={notify} plan={plan} project={project}
      selection={selection && {...selection,plan}} draftVoice={draftVoice ?? null} done={(item)=>openProduction.mutate(item)}/>}
    {editingTemplate && <TemplateDialog project={project} plan={plan} template={selection?.projectTemplate ?? null} close={()=>setEditingTemplate(false)} saved={(item)=>{
      setEditingTemplate(false);setSelection({id:item.id,plan:item.plan,projectTemplate:item});markSaved(baseline);notify(`Plantilla guardada · revisión ${item.revision}.`);
    }}/>}
  </div>;
}
