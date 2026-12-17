"use client";

import {useState} from "react";
import {useQuery,useQueryClient} from "@tanstack/react-query";
import {parseContract,type CaptionTrack,type CreativePlan,type ProductionBrief} from "@apve/contracts";
import {api,type SubtitleReview,type Voice} from "../../shared/api/client.js";
import {useAutosave} from "../../shared/hooks/use-autosave.js";
import {InspectorJson} from "./inspector-json.js";

export type SceneVoiceControls={
  voices:Voice[];voiceId:string;outputLabel:string;status:string|undefined;
  choose:(id:string)=>void;
};

type ReviewDraft={id:string;executionVersion:number;expectedRevision:number;captionTrack:CaptionTrack};
export type SubtitleReviewControls={track:CaptionTrack|undefined;status:string|null;error:string|null;change:(track:CaptionTrack)=>void};

export function useSubtitleReview(id:string|null,enabled:boolean) {
  const client=useQueryClient();
  const query=useQuery({queryKey:["subtitleReview",id],queryFn:()=>api.subtitleReview(id ?? ""),enabled:!!id&&enabled,retry:false,staleTime:Infinity});
  const [draft,setDraft]=useState<ReviewDraft|null>(null);
  const autosave=useAutosave<ReviewDraft>(async(edit)=>{
    const key=["subtitleReview",edit.id];
    const current=client.getQueryData<SubtitleReview>(key);
    const revision=current?.executionVersion===edit.executionVersion ? current.revision : edit.expectedRevision;
    const saved=await api.saveSubtitleReview(edit.id,{expectedRevision:revision,executionVersion:edit.executionVersion,captionTrack:edit.captionTrack});
    client.setQueryData(key,saved);
    setDraft((pending)=>pending===edit ? null : pending);
  });
  const currentDraft=draft?.id===id && draft.executionVersion===query.data?.executionVersion ? draft : null;
  const controls:SubtitleReviewControls={
    track:currentDraft?.captionTrack ?? query.data?.captionTrack,
    status:currentDraft && (autosave.status==="pending"||autosave.status==="saving") ? "Guardando subtítulos…" : null,
    error:currentDraft ? autosave.error : null,
    change:(captionTrack)=>{
      if(!id||!query.data)return;
      const edit={id,captionTrack,executionVersion:query.data.executionVersion,expectedRevision:query.data.revision};
      setDraft(edit);autosave.enqueue(edit);
    },
  };
  return {controls,flush:autosave.flush};
}

type TimeRange={start:number;end:number};
const formatTime=(us:number)=>`${(us/1e6).toFixed(2)} s`;

function NarrationReview({scene,range,productionId,brief,review}:{scene:CreativePlan["scenes"][number];range:TimeRange;productionId:string|null;brief:ProductionBrief|undefined;review:SubtitleReviewControls}) {
  const enabled=!!productionId && brief?.audioMode!==undefined && brief.audioMode!=="none";
  const alignment=useQuery({queryKey:["alignment",productionId],queryFn:()=>api.alignment(productionId ?? ""),enabled,retry:false});
  const audio=useQuery({queryKey:["audio",productionId],queryFn:()=>api.audio(productionId ?? ""),enabled,retry:false});
  const captionId=audio.data?.captions?.id;
  const captions=useQuery({queryKey:["captions",captionId],queryFn:()=>api.captions(captionId ?? ""),enabled:!!captionId&&!review.track,retry:false});
  const segment=alignment.data?.segments.find((item)=>item.id===scene.id);
  const usesSceneScript=brief?.audioMode==="generated" && !brief.script;
  const words=alignment.data?.words.filter((word)=>segment || usesSceneScript
    ? word.segmentId===scene.id
    : word.startUs!==null && word.startUs>=range.start && word.startUs<range.end) ?? [];
  const wordIds=new Set(words.map((word)=>word.wordId));
  const start=segment?.startUs ?? range.start;
  const end=Math.min(segment?.endUs ?? range.end,audio.data?.durationUs ?? 0);
  const cues=(review.track ?? captions.data)?.cues.filter((cue)=>cue.wordIds.some((id)=>wordIds.has(id)) || (cue.wordIds.length===0&&cue.startUs<end&&cue.endUs>start)) ?? [];
  const timingJson=words.length ? JSON.stringify({
    sceneId:scene.id,
    words:words.map(({wordId,original,startUs,endUs,status,segmentId})=>({wordId,original,startUs,endUs,status,segmentId})),
  },null,2) : null;
  const fetching=enabled&&(audio.isFetching||alignment.isFetching||captions.isFetching);
  return <div className="form-section word-review">
    <h3>Subtítulos del render</h3>
    {audio.data?.voice && end>start && (!usesSceneScript || !!segment) && <audio controls src={`${api.download(audio.data.voice.id)}#t=${start/1e6},${end/1e6}`} aria-label="Narración"/>}
    {cues.length>0 && <div className="word-list" aria-label="Subtítulos de la escena">{cues.map((cue)=><div key={cue.id}><span>{cue.text}</span><span className="timecode">{formatTime(cue.startUs)}</span></div>)}</div>}
    {timingJson && <>
      <h4>JSON de palabras y tiempos</h4>
      <p className="help-text">Alineación de esta escena en microsegundos. Solo lectura.</p>
      <pre className="word-timing-json" aria-label="JSON de palabras y tiempos" tabIndex={0}>{timingJson}</pre>
    </>}
    {words.length>0 && <><h4>Tiempos por palabra</h4><div className="word-list" aria-label="Palabras y tiempos">{words.map((word)=><div key={word.wordId}><span>{word.original}</span><span className="timecode">{word.startUs===null ? "Sin alinear" : `${formatTime(word.startUs)}${word.endUs===null ? "" : ` – ${formatTime(word.endUs)}`}`}</span></div>)}</div></>}
    {!cues.length && <p className="help-text">{fetching ? "Cargando subtítulos y tiempos…" : audio.data ? "El render no tiene subtítulos para esta escena." : "Renderiza la producción con voz para ver aquí los subtítulos y el JSON de palabras y tiempos."}</p>}
    {review.track && <details><summary>Editar propiedades JSON</summary>
      <p className="help-text">Edita el texto, los tiempos en microsegundos y el estilo de la revisión.</p>
      <InspectorJson value={review.track} label="JSON de subtítulos" parse={(input)=>parseContract("caption-track",input)} change={review.change}/>
      {review.status && <p role="status" className="help-text">{review.status}</p>}
      {review.error && <p role="alert" className="form-error">{review.error}</p>}
    </details>}
  </div>;
}

export function SceneAudio({scene,range,productionId,brief,editable,voice,review}:{scene:CreativePlan["scenes"][number];range:TimeRange;productionId:string|null;brief:ProductionBrief|undefined;editable:boolean;voice:SceneVoiceControls;review:SubtitleReviewControls}) {
  return <>
    <div className="form-section">
      <p className="help-text">Audio de salida · {voice.outputLabel}</p>
      <label className="form-field"><span>Voz de la producción</span><select value={voice.voiceId} onChange={(event)=>voice.choose(event.currentTarget.value)} disabled={!editable||!voice.voices.length}>
        <option value="" disabled>Selecciona una voz</option>
        {voice.voices.map((profile)=><option key={profile.id} value={profile.id} disabled={profile.available===false}>{profile.label}{profile.available===false ? " · No disponible" : ""}</option>)}
      </select></label>
      {voice.status && <p className="help-text">{voice.status}</p>}
    </div>
    <NarrationReview scene={scene} range={range} productionId={productionId} brief={brief} review={review}/>
  </>;
}
