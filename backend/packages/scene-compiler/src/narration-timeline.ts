import type {CaptionTrack,CreativePlan,WordAlignment} from "@apve/contracts";
import {timeFrame} from "./timing.js";

type AudioWindow={sceneId:string;sourceStartFrame:number;sourceEndFrame:number;startFrame:number};
export type TimedWord={id:string;text:string;startUs:number;endUs:number};

function frameTime(frame:number,fps:number) {
  return Math.round(frame*1_000_000/fps);
}

export function mixedNarrationTimeline(scenes:CreativePlan["scenes"],alignment:WordAlignment,fps:number) {
  const segments=new Map(alignment.segments.map((segment)=>[segment.id,segment]));
  const voiced=scenes.flatMap((scene)=>{
    const segment=segments.get(scene.id);
    return scene.narration?.trim() && segment && segment.startUs!==null && segment.endUs!==null
      ? [{id:scene.id,startUs:segment.startUs,endUs:segment.endUs}] : [];
  });
  if(!voiced.length || voiced.length===scenes.length)return undefined;

  const sourceFrames=timeFrame(alignment.durationUs,fps,"ceil");
  const cuts=[0,...voiced.slice(1).map((segment,index)=>{
    const preceding=voiced[index]!;
    return timeFrame(Math.round((preceding.endUs+segment.startUs)/2),fps,"nearest");
  }),sourceFrames];
  const sourceSpans=new Map(voiced.map((segment,index)=>[segment.id,{sourceStartFrame:cuts[index]!,sourceEndFrame:cuts[index+1]!}]));
  const windows:AudioWindow[]=[];
  const sceneEnds=new Map<string,number>();
  let elapsedUs=0;
  let priorFrame=0;
  for(const scene of scenes){
    const nominalStart=timeFrame(elapsedUs,fps,"nearest");
    elapsedUs+=Math.round(scene.targetDurationSeconds*1_000_000);
    const nominalFrames=timeFrame(elapsedUs,fps,"nearest")-nominalStart;
    const span=sourceSpans.get(scene.id);
    const startFrame=priorFrame;
    const endFrame=startFrame+Math.max(1,nominalFrames,span ? span.sourceEndFrame-span.sourceStartFrame : 0);
    sceneEnds.set(scene.id,endFrame);
    if(span)windows.push({sceneId:scene.id,startFrame,...span});
    priorFrame=endFrame;
  }
  return {windows,sceneEnds,sourceFrames};
}

export function placeMixedCaptions(track:CaptionTrack,words:TimedWord[],alignment:WordAlignment,windows:AudioWindow[],fps:number) {
  const byScene=new Map(windows.map((window)=>[window.sceneId,window]));
  const sourceWindows=windows.map((window)=>({window,startUs:frameTime(window.sourceStartFrame,fps),endUs:frameTime(window.sourceEndFrame,fps)}));
  const wordWindows=new Map<string,AudioWindow>();
  for(const word of alignment.words){
    const window=byScene.get(word.segmentId);
    if(window)wordWindows.set(word.wordId,window);
  }
  const originals=new Map(alignment.words.map((word)=>[word.wordId,word.original]));
  const displayWords=new Map(words.map((word)=>[word.id,word]));
  const shifted=words.flatMap((word)=>{
    const window=wordWindows.get(word.id) ?? sourceWindows.find((span)=>word.startUs<span.endUs && word.endUs>span.startUs)?.window;
    if(!window)return [];
    wordWindows.set(word.id,window);
    const startUs=frameTime(window.startFrame,fps);
    const offsetUs=startUs-frameTime(window.sourceStartFrame,fps);
    const endUs=frameTime(window.sourceEndFrame,fps)+offsetUs;
    const start=Math.max(startUs,word.startUs+offsetUs);
    const end=Math.min(endUs,word.endUs+offsetUs);
    return start<end ? [{...word,startUs:start,endUs:end}] : [];
  });
  const cues=sourceWindows.flatMap(({window,startUs,endUs})=>{
    const offsetUs=frameTime(window.startFrame,fps)-startUs;
    return track.cues.flatMap((cue)=>{
      const wordIds=cue.wordIds.filter((id)=>wordWindows.get(id)===window);
      if(cue.wordIds.length && !wordIds.length)return [];
      const complete=wordIds.length===cue.wordIds.length;
      const first=complete ? undefined : displayWords.get(wordIds[0] ?? "");
      const last=complete ? undefined : displayWords.get(wordIds.at(-1) ?? "");
      const start=Math.max(startUs,cue.startUs,first?.startUs ?? cue.startUs)+offsetUs;
      const end=Math.min(endUs,cue.endUs,last?.endUs ?? cue.endUs)+offsetUs;
      if(start>=end)return [];
      const text=complete ? cue.text : wordIds.map((id)=>displayWords.get(id)?.text ?? originals.get(id)).join(" ");
      return [{wordIds,text,startUs:start,endUs:end}];
    });
  });
  return {captions:{...track,cues:cues.map((cue,index)=>({...cue,id:`mixed-caption-${index+1}`}))},words:shifted};
}
