"use client";

import {useCallback,useMemo,useRef,useState} from "react";
import {Player,type PlayerRef} from "@remotion/player";
import {CirclePlus,Clapperboard,Film,Layers3,Mic,Pause,Play,SkipBack,SkipForward,Trash2,Type,Volume2,VolumeX,X} from "lucide-react";
import {GeneratorComposition} from "@apve/video-compositions";
import {getDefinition,listDefinitions,validateProps} from "@apve/component-registry/catalog";
import {compilePlan,contentHash,datasetProps,snapshotBuiltins} from "@apve/scene-compiler";
import type {CreativePlan,Dataset,JsonObject,ProductionBrief,ResourceManifest} from "@apve/contracts";
import {Button} from "../../shared/ui/button.js";
import {usePauseMediaOnExit,usePlayerAudition,usePlayerEvents,usePlayerSeek} from "../../shared/hooks/use-player-sync.js";
import {SceneAudio,type SceneVoiceControls,type SubtitleReviewControls} from "./scene-narration.js";
import {InspectorJson} from "./inspector-json.js";

type Scene = CreativePlan["scenes"][number];
type Layer = Scene["layers"][number];
type InspectorTab = "Propiedades"|"Guion"|"Audio";
const types = listDefinitions();
const builtins=snapshotBuiltins();
const builtinIds=new Set(builtins.resources.map((item)=>item.resourceId));
const reviewVersions=snapshotBuiltins(true).resources.filter((item)=>!builtinIds.has(item.resourceId));
const stamp=(time:number)=>`${String(Math.floor(time/60)).padStart(2,"0")}:${String(Math.floor(time%60)).padStart(2,"0")}`;

export function layerLabel(layer:Layer) {
  try {return getDefinition(layer).label;} catch {return layer.componentId;}
}
export function sceneLabel(scene:Scene) {
  const title = scene.layers.find((layer)=>layer.componentId==="typography.animated-title")?.props.text;
  return typeof title==="string" ? title.replace(/\n/g," ") : scene.narrativePurpose;
}

export function SceneList({scenes,selected,select,add,remove,editable}:{scenes:Scene[];selected:string;select:(id:string)=>void;add:()=>void;remove:()=>void;editable:boolean}) {
  return <section className="scene-pane" aria-label="Escenas">
    <header className="panel-header"><div><Clapperboard size={16}/><h2>Escenas</h2><span className="count">{scenes.length}</span></div><div>
      <Button variant="icon" onClick={add} disabled={!editable} aria-label="Añadir escena" title="Añadir escena"><CirclePlus size={18}/></Button>
      <Button variant="icon" onClick={remove} disabled={!editable||scenes.length<=1} aria-label="Eliminar escena" title="Eliminar escena seleccionada"><Trash2 size={15}/></Button>
    </div></header>
    <div className="scene-list">{scenes.map((scene,i)=><button key={scene.id} type="button" className={`scene-item ${selected===scene.id ? "active" : ""}`} onClick={()=>select(scene.id)} aria-current={selected===scene.id ? "true" : undefined}>
      <span className={`scene-index tone-${i%4}`}>{String(i+1).padStart(2,"0")}</span>
      <span className="scene-name"><strong>{sceneLabel(scene)}</strong><small>{[scene.environment,...scene.layers].filter(Boolean).length} capas</small></span>
      <span className="timecode">{String(scene.targetDurationSeconds)} s</span>
    </button>)}</div>
    <Button className="add-scene" variant="quiet" onClick={add} disabled={!editable}><CirclePlus size={16}/> Añadir escena</Button>
  </section>;
}

export type SceneAudition={sceneId:string;src:string;id:number};

export function EditorPreview({plan,selected,select,duration,savedPreview,approvedResources,audition,prepareNarration,preparingNarration}:{plan:CreativePlan;selected:string;select:(id:string)=>void;duration:number;savedPreview?:string;approvedResources:ResourceManifest[]|undefined;audition?:SceneAudition|undefined;prepareNarration:()=>boolean;preparingNarration:boolean}) {
  const player=useRef<PlayerRef>(null);
  const auditionAudio=useRef<HTMLAudioElement>(null);
  const renderedVideo=useRef<HTMLVideoElement>(null);
  const [frame,setFrame]=useState(0);
  const [requestedFrame,setRequestedFrame]=useState<{id:string;frame:number}|null>(null);
  const [playing,setPlaying]=useState(false);
  const [volume,setVolume]=useState(1);
  const [muted,setMuted]=useState(false);
  const lastAudibleVolume=useRef(1);
  const [renderedAt,setRenderedAt]=useState<number|null>(null);
  const auditionId=audition?.id ?? -1;
  const active=!!savedPreview && renderedAt===auditionId;
  const registry=useMemo(()=>{
    const allowed=reviewVersions.filter((candidate)=>approvedResources?.some((item)=>item.status==="APPROVED"&&item.id===candidate.resourceId&&item.version===candidate.version&&item.contentHash===candidate.contentHash));
    if(!allowed.length)return builtins;
    const resources=[...builtins.resources,...allowed];
    return {...builtins,resources,id:`registry-${contentHash(resources)}`};
  },[approvedResources]);
  const compiled=useMemo(()=>{
    const pendingAnchors=plan.scenes.some((scene)=>scene.anchors?.length);
    const visualPlan=pendingAnchors ? {...plan,scenes:plan.scenes.map((scene)=>({...scene,anchors:[]}))} : plan;
    try {return {dsl:compilePlan(visualPlan,{registry}),error:null,pendingAnchors};}
    catch(error) {return {dsl:null,error:error instanceof Error ? error.message : "Falló la validación del plan.",pendingAnchors:false};}
  },[plan,registry]);
  const offsets=useMemo(()=>{
    let cursor=0;
    let elapsedUs=0;
    return plan.scenes.map((scene)=>{
      const start=cursor;
      elapsedUs+=Math.round(scene.targetDurationSeconds*1_000_000);
      cursor=Math.max(start+1,Math.round(elapsedUs*30/1_000_000));
      return {id:scene.id,start,end:cursor};
    });
  },[plan.scenes]);
  const playingRef=useRef(false);

  const listeners=useMemo(()=>({
    frame:(event:{detail:{frame:number}})=>{
      setFrame(event.detail.frame);
      if(playingRef.current){
        const active=offsets.find((item)=>event.detail.frame>=item.start&&event.detail.frame<item.end);
        if(active)select(active.id);
      }
    },
    play:()=>{playingRef.current=true;setPlaying(true);},
    pause:()=>{playingRef.current=false;setPlaying(false);},
  }),[offsets,select]);
  usePlayerEvents(player,compiled.dsl,!active,listeners);
  const selectedRange=offsets.find((item)=>item.id===selected);
  const voicedRange=offsets.find((item)=>item.id===audition?.sceneId);
  const seekingWithinScene=requestedFrame?.id===selected ? requestedFrame.frame : undefined;
  usePlayerSeek(player,selectedRange ? Math.min(selectedRange.end-1,seekingWithinScene ?? selectedRange.start+24) : undefined,playingRef,!active);
  usePlayerAudition(player,auditionAudio,audition?.id,voicedRange,!active && !!compiled.dsl);
  usePauseMediaOnExit(renderedVideo,active);
  const frames=compiled.dsl?.durationInFrames ?? Math.max(1,Math.round(duration*30));
  const seek=(value:number)=>{
    player.current?.seekTo(value);
    const next=offsets.find((item)=>value>=item.start&&value<item.end);
    if(next){setRequestedFrame({id:next.id,frame:value});select(next.id);}
  };
  const updateVolume=(level:number,isMuted:boolean)=>{
    if(level>0)lastAudibleVolume.current=level;
    setVolume(level);
    setMuted(isMuted);
  };
  const setPlaybackVolume=(level:number,isMuted:boolean)=>{
    updateVolume(level,isMuted);
    const current=player.current;
    if(!current)return;
    current.setVolume(level);
    if(isMuted)current.mute();
    else current.unmute();
  };
  const syncRenderedVolume=useCallback((video:HTMLVideoElement|null)=>{
    renderedVideo.current=video;
    if(!video)return;
    video.muted=muted;
    video.volume=volume;
  },[muted,volume]);
  const syncAuditionVolume=useCallback((audio:HTMLAudioElement|null)=>{
    auditionAudio.current=audio;
    if(!audio)return;
    audio.muted=muted;
    audio.volume=volume;
  },[muted,volume]);
  const silent=muted || volume===0;
  const volumePercent=Math.round(volume*100);
  return <section className="preview-column" aria-label="Previsualización">
    <header className="panel-header preview-header"><div><Film size={16}/><h2>Previsualización</h2></div>
      <div>{savedPreview && <button type="button" className={`text-button ${active ? "selected" : ""}`} onClick={()=>{
        if(!active){
          player.current?.pause();
          playingRef.current=false;
          setPlaying(false);
        }
        setRenderedAt(active ? null : auditionId);
      }}>{active ? "Ver plan" : "Ver render"}</button>}<span className="format-pill">9:16</span><span className="format-pill">30 FPS</span></div>
    </header>
    <div className="preview-stage">
      {active ? <video ref={syncRenderedVolume} controls src={savedPreview} aria-label="Previsualización renderizada" className="rendered-preview" onVolumeChange={(event)=>{
        updateVolume(event.currentTarget.volume,event.currentTarget.muted);
      }}/>
        : compiled.dsl ? <><Player ref={player} component={GeneratorComposition} inputProps={{dsl:compiled.dsl}}
          durationInFrames={compiled.dsl.durationInFrames} compositionWidth={1080} compositionHeight={1920} fps={30}
          style={{height:"100%",width:"auto",aspectRatio:"9 / 16",maxWidth:"100%"}} aria-label="Reproductor APVE"
          initiallyMuted={muted} initialVolume={volume} numberOfSharedAudioTags={4} acknowledgeRemotionLicense/>
          {audition && voicedRange && <audio ref={syncAuditionVolume} src={audition.src} preload="auto" hidden aria-label="Narración de la escena en previsualización"/>}
          {compiled.pendingAnchors && <span className="preview-alignment-note">Anclas de palabra pendientes de alineación</span>}
        </>
        : <div className="preview-error" role="status"><Film size={24}/><strong>Revisa el plan</strong><p>{compiled.error}</p></div>}
    </div>
    <div className={`transport${active ? " transport-rendered" : ""}`}>
      {!active && <span className="timecode transport-current">{stamp(frame/30)}<span> / {stamp(frames/30)}</span></span>}
      {!active && <div className="transport-buttons">
        <Button variant="icon" title="Primera imagen" aria-label="Primera imagen" onClick={()=>seek(0)} disabled={!compiled.dsl}><SkipBack size={17}/></Button>
        <Button variant="icon" className="play-button" aria-label={preparingNarration ? "Preparando voz" : playing ? "Pausar" : "Reproducir"} onClick={()=>{
          if(player.current?.isPlaying() || !prepareNarration())player.current?.toggle();
        }} disabled={!compiled.dsl||preparingNarration}>{playing ? <Pause size={18} fill="currentColor"/> : <Play size={18} fill="currentColor"/>}</Button>
        <Button variant="icon" title="Última imagen" aria-label="Última imagen" onClick={()=>seek(frames-1)} disabled={!compiled.dsl}><SkipForward size={17}/></Button>
      </div>}
      <div className="transport-volume">
        <Button variant="icon" title={silent ? "Activar sonido" : "Silenciar"} aria-label={silent ? "Activar sonido" : "Silenciar"} disabled={!active&&!compiled.dsl} onClick={()=>setPlaybackVolume(volume || lastAudibleVolume.current,!silent)}>{silent ? <VolumeX size={17}/> : <Volume2 size={17}/>}</Button>
        <input type="range" aria-label="Volumen de la previsualización" aria-valuetext={`${volumePercent} %`} min={0} max={100} value={volumePercent} disabled={!active&&!compiled.dsl} onChange={(event)=>setPlaybackVolume(event.currentTarget.valueAsNumber/100,false)}/>
      </div>
    </div>
    <Timeline plan={plan} selected={selected} select={select} frame={frame} seek={seek}/>
  </section>;
}

function Timeline({plan,selected,select,frame,seek}:{plan:CreativePlan;selected:string;select:(id:string)=>void;frame:number;seek:(frame:number)=>void}) {
  const total=plan.scenes.reduce((sum,scene)=>sum+scene.targetDurationSeconds,0);
  return <section className="timeline" aria-label="Timeline">
    <header className="panel-header"><div><Layers3 size={16}/><h2>Timeline</h2></div><span className="timecode">{stamp(total)}</span></header>
    <div className="timeline-content">
      <div className="track-label"><span>Video</span><span>Audio</span></div>
      <div className="tracks">
        <div className="ruler">{[0,.25,.5,.75,1].map((percent)=><span key={percent}>{stamp(total*percent)}</span>)}</div>
        <input className="scrubber" type="range" aria-label="Posición del timeline" min={0} max={Math.max(0,Math.round(total*30)-1)} value={Math.min(frame,Math.max(0,Math.round(total*30)-1))} onChange={(event)=>seek(Number(event.currentTarget.value))}/>
        <div className="track video-track">{plan.scenes.map((scene,index)=><button type="button" title={sceneLabel(scene)} key={scene.id} className={`timeline-block tone-${index%4} ${selected===scene.id ? "active" : ""}`} style={{flexGrow:scene.targetDurationSeconds}} onClick={()=>select(scene.id)}>{sceneLabel(scene)}</button>)}</div>
        <div className="track audio-track">{plan.scenes.map((scene)=><div key={scene.id} style={{flexGrow:scene.targetDurationSeconds}} className={scene.narration ? "narrated" : ""}>{scene.narration ? <Mic size={13}/> : null}</div>)}</div>
      </div>
    </div>
  </section>;
}

function ChartSettings({layer,datasets,apply}:{layer:Layer;datasets:Dataset[];apply:(props:JsonObject)=>void}) {
  const configured=layer.props.dataset;
  const binding=configured && typeof configured==="object" && !Array.isArray(configured) ? configured : undefined;
  const dataset=datasets.find((item)=>item.id===binding?.id);
  const kpi=["data.kpi-widget","data.animated-counter"].includes(layer.componentId);
  const limit=kpi ? 1 : ["data.bar-chart-3d","data.data-driven-building"].includes(layer.componentId) ? 7 : 8;
  return <div className="form-stack">
    <label className="form-field"><span>Conjunto de datos</span><select value={dataset?.id ?? ""} onChange={(event)=>{
      const next=datasets.find((item)=>item.id===event.currentTarget.value);
      const number=next?.columns.find((column)=>column.kind==="number");
      if(!next || !number)return;
      const label=next.columns.find((column)=>column.kind!=="number") ?? next.columns[0];
      const props={...layer.props};
      for(const key of ["data","value","values","labels","synthetic","unit"])delete props[key];
      props.dataset={id:next.id,valueKey:number.key,...(!kpi && label ? {labelKey:label.key} : {}),rowIndices:next.rows.slice(0,limit).map((_,index)=>index)};
      if(!number.unit && typeof layer.props.unit==="string")props.unit=layer.props.unit;
      apply(props);
    }}><option value="" disabled>Selecciona datos</option>{datasets.map((item)=><option key={item.id} value={item.id} disabled={!item.columns.some((column)=>column.kind==="number")}>{item.title}</option>)}</select></label>
    {dataset && binding && <>
      <label className="form-field"><span>Columna numérica</span><select value={String(binding.valueKey)} onChange={(event)=>{
        const key=event.currentTarget.value;
        const props={...layer.props};
        if(dataset.columns.find((column)=>column.key===key)?.unit)delete props.unit;
        apply({...props,dataset:{...binding,valueKey:key}});
      }}>{dataset.columns.filter((column)=>column.kind==="number").map((column)=><option key={column.key} value={column.key}>{column.label}</option>)}</select></label>
      {!kpi && <label className="form-field"><span>Etiquetas</span><select value={String(binding.labelKey)} onChange={(event)=>apply({...layer.props,dataset:{...binding,labelKey:event.currentTarget.value}})}>{dataset.columns.map((column)=><option key={column.key} value={column.key}>{column.label}</option>)}</select></label>}
      {!dataset.columns.find((column)=>column.key===binding.valueKey)?.unit && <label className="form-field"><span>Unidad</span><input value={String(layer.props.unit ?? "")} onChange={(event)=>apply({...layer.props,unit:event.currentTarget.value})}/></label>}
      <p className="help-text">{Array.isArray(binding.rowIndices) ? binding.rowIndices.length : dataset.rows.length} de {dataset.rows.length} filas. Para elegir otras filas, edita las propiedades JSON.</p>
    </>}
  </div>;
}

type InspectorProps={
  scene:Scene;tab:InspectorTab;inspect:(tab:InspectorTab)=>void;patch:(update:(scene:Scene)=>Scene)=>void;
  changeNarration:(text:string)=>void;productionId:string|null;brief:ProductionBrief|undefined;datasets:Dataset[];approvedResources:ResourceManifest[]|undefined;
  editable:boolean;saveStatus:string|null;saveError:string|null;voice:SceneVoiceControls;range:{start:number;end:number};review:SubtitleReviewControls;
};

function withoutLayer(scene:Scene,index:number):Scene {
  const all=[...(scene.environment ? [scene.environment] : []),...scene.layers];
  if(all.length<=1 || !all[index])return scene;
  const layerId=(item:Layer,position:number)=>item.id ?? `layer-${position+1}`;
  const removed=layerId(all[index],index);
  const kept=all.flatMap((item,position)=>position===index ? [] : [{...item,id:layerId(item,position)}]);
  const environment=scene.environment && index!==0 ? kept.shift() : undefined;
  const result={...scene,layers:kept,...(scene.anchors ? {anchors:scene.anchors.filter((anchor)=>anchor.target!==removed)} : {})};
  if(environment)result.environment=environment;
  else delete result.environment;
  return result;
}

export function Inspector({scene,tab,inspect,patch,changeNarration,productionId,brief,datasets,approvedResources,editable,saveStatus,saveError,voice,range,review}:InspectorProps) {
  const [layerIndex,selectLayer]=useState(0);
  const layer = scene.layers[layerIndex];
  const headline=scene.layers.findIndex((item)=>item.componentId==="typography.animated-title");
  const title = scene.layers[headline]?.props.text;
  const available=types.filter((definition)=>!definition.review||approvedResources?.some((resource)=>resource.id===definition.id&&resource.version===definition.version&&resource.status==="APPROVED"));
  const replaceLayer=(i:number,update:(layer:Layer)=>Layer)=>patch((prior)=>({...prior,layers:prior.layers.map((item,index)=>index===i ? update(item) : item)}));
  const canRemoveLayer=scene.layers.length+Number(!!scene.environment)>1;
  const removeLayer=(index:number)=>{
    patch((prior)=>withoutLayer(prior,index+Number(!!prior.environment)));
    if(index>=0 && index<=layerIndex)selectLayer(Math.max(0,layerIndex-1));
  };
  const removeControl=(item:Layer,index:number)=><Button variant="icon" className="layer-remove" aria-label={`Eliminar capa ${layerLabel(item)}`} title={canRemoveLayer ? "Eliminar capa" : "La escena necesita una capa visual"} disabled={!canRemoveLayer} onClick={()=>removeLayer(index)}><X size={14}/></Button>;
  return <section className="inspector" aria-label="Inspector">
    <header className="panel-header"><div><Layers3 size={16}/><h2>Inspector</h2></div></header>
    <div className="inspector-tabs" role="tablist" aria-label="Secciones del inspector">
      {(["Propiedades","Guion","Audio"] as const).map((item)=><button key={item} type="button" role="tab" aria-selected={tab===item} onClick={()=>inspect(item)}>{item}</button>)}
    </div>
    <div className="inspection-content" role="tabpanel" aria-label={tab}>
      {saveStatus && <p className="inspector-status help-text" role="status">{saveStatus}</p>}
      {saveError && <p className="inspector-status form-error" role="alert">{saveError}</p>}
      {tab==="Propiedades" && <>
        <fieldset className="inspection-fields" disabled={!editable}>
        <div className="form-section">
          <h3>Escena</h3>
          {typeof title==="string" && <label className="form-field"><span>Título</span><textarea rows={2} aria-label="Título de escena" maxLength={118} value={title} onChange={(event)=>{
            const text=event.currentTarget.value;
            replaceLayer(headline,(prior)=>({...prior,props:{...prior.props,text}}));
          }}/></label>}
          <div className="form-columns">
            <label className="form-field"><span>Duración (s)</span><input aria-label="Duración de escena" type="number" min={1} max={3600} value={scene.targetDurationSeconds} onChange={(event)=>{
              const duration=event.currentTarget.valueAsNumber;
              if(Number.isFinite(duration)&&duration>=1&&duration<=3600)patch((prior)=>({...prior,targetDurationSeconds:duration}));
            }}/></label>
            <label className="form-field"><span>Transición</span><select value={scene.transition?.kind ?? "cut"} onChange={(event)=>{
              const kind=event.currentTarget.value as NonNullable<Scene["transition"]>["kind"];
              patch((prior)=>({...prior,transition:{kind,durationInFrames:kind==="cut" ? 0 : Math.min(18,Math.round(prior.targetDurationSeconds*30)-1)}}));
            }}><option value="cut">Corte</option><option value="fade">Fundido</option><option value="slide">Deslizamiento</option><option value="wipe">Barrido</option></select></label>
          </div>
          {scene.environment && <label className="form-field"><span>Cámara</span><select value={scene.camera?.preset ?? "camera.orbit"} onChange={(event)=>{
            const preset=event.currentTarget.value;
            patch((prior)=>({...prior,camera:{preset}}));
          }}><option value="camera.orbit">Órbita</option><option value="camera.dolly-forward">Acercamiento</option><option value="camera.pan">Paneo</option><option value="camera.fixed">Fija</option></select></label>}
          {scene.environment && <label className="form-field"><span>Iluminación</span><select value={String(scene.environment.props.lighting ?? "dusk")} onChange={(event)=>{
            const lighting=event.currentTarget.value;
            patch((prior)=>prior.environment ? {...prior,environment:{...prior.environment,props:{...prior.environment.props,lighting}}} : prior);
          }}><option value="day">Día</option><option value="dusk">Atardecer</option><option value="night">Noche</option></select></label>}
        </div>
        <div className="form-section">
          <h3>Capas</h3>
          <div className="layers-select">
            {scene.environment && <div className="layer-item"><div className="layer-row"><Film size={15}/><span>{layerLabel(scene.environment)}</span></div>{removeControl(scene.environment,-1)}</div>}
            {scene.layers.map((item,i)=><div className="layer-item" key={item.id ?? i}>
              <button type="button" className={`layer-row ${i===layerIndex ? "selected" : ""}`} aria-pressed={i===layerIndex} onClick={()=>selectLayer(i)}><Type size={15}/><span>{layerLabel(item)}</span></button>
              {removeControl(item,i)}
            </div>)}
          </div>
          {layer && layer.componentId.startsWith("data.") && datasets.length > 0 && <ChartSettings layer={layer} datasets={datasets} apply={(props)=>replaceLayer(layerIndex,(prior)=>({...prior,props}))}/>}
          {layer && <details><summary>Editar propiedades de la capa</summary><InspectorJson key={layer.id ?? layerIndex} value={layer.props} label="Propiedades JSON" parse={(input)=>{
            if(!input || typeof input!=="object" || Array.isArray(input))throw new Error("Escribe un objeto JSON.");
            const props=input as JsonObject;
            validateProps(layer,datasetProps(layer.componentId,props,new Map(datasets.map((item)=>[item.id,item]))));
            return props;
          }} change={(props)=>replaceLayer(layerIndex,(prior)=>({...prior,props}))}/></details>}
          <details><summary>Agregar capa desde el registro</summary>
            <select aria-label="Nuevo componente" defaultValue="" onChange={(event)=>{
              const def=available.find((item)=>item.id===event.currentTarget.value);
              if(!def)return;
              event.currentTarget.value="";
              const schemas=def.schema.properties as Record<string,{type?:string;enum?:string[]}>;
              const required=def.schema.required as string[];
              const props:JsonObject={};
              for(const property of required){
                if(property==="items") props[property]=[{label:"Elemento"}];
                else if(property==="data") props[property]=[{label:"A",value:1}];
                else if(property==="values") props[property]=[1];
                else if(property==="labels") props[property]=["A"];
                else if(property==="lines") props[property]=["Nueva línea"];
                else props[property]=schemas[property]?.type==="number" ? 1 : (schemas[property]?.enum?.[0] ?? def.label);
              }
              if(Object.hasOwn(schemas,"synthetic"))props.synthetic=true;
              patch((prior)=>({...prior,layers:[...prior.layers,{id:`layer-${crypto.randomUUID()}`,componentId:def.id,version:def.version,props}]}));
              selectLayer(scene.layers.length);
            }}><option value="" disabled>Selecciona un componente</option>{available.map((item)=><option key={item.id} value={item.id}>{item.label}</option>)}</select>
          </details>
        </div>
        </fieldset>
      </>}
      {tab==="Guion" && <div className="form-section">
        <label className="form-field"><span>Propósito de la escena</span><input readOnly={!editable} maxLength={16384} value={scene.narrativePurpose} onChange={(event)=>{
          const value=event.currentTarget.value;
          patch((prior)=>({...prior,narrativePurpose:value}));
        }}/></label>
        <label className="form-field"><span>Narración</span><textarea readOnly={!editable} rows={9} maxLength={16384} placeholder="Escribe el guion de la escena…" value={scene.narration ?? ""} onChange={(event)=>changeNarration(event.currentTarget.value)}/></label>
      </div>}
      {tab==="Audio" && <SceneAudio scene={scene} range={range} productionId={productionId} brief={brief} editable={editable} voice={voice} review={review}/>}
    </div>
  </section>;
}
