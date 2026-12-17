import {useEffect,useRef,type RefObject} from "react";
import type {PlayerRef} from "@remotion/player";

type FrameEvent = {detail:{frame:number}};

export function usePlayerEvents(
  player:RefObject<PlayerRef|null>, revision:object|null, active:boolean,
  listeners:{frame:(event:FrameEvent)=>void;play:()=>void;pause:()=>void},
) {
  useEffect(()=>{
    const current=player.current;
    if(!current || !active)return;
    current.addEventListener("frameupdate",listeners.frame);
    current.addEventListener("play",listeners.play);
    current.addEventListener("pause",listeners.pause);
    current.addEventListener("ended",listeners.pause);
    return ()=>{
      current.removeEventListener("frameupdate",listeners.frame);
      current.removeEventListener("play",listeners.play);
      current.removeEventListener("pause",listeners.pause);
      current.removeEventListener("ended",listeners.pause);
    };
  },[player,revision,active,listeners]);
}

export function usePlayerSeek(player:RefObject<PlayerRef|null>, frame:number|undefined, playing:RefObject<boolean>, active:boolean) {
  useEffect(()=>{
    if(active && !playing.current && frame!==undefined)player.current?.seekTo(frame);
  },[player,frame,playing,active]);
}

export function usePauseMediaOnExit(media:RefObject<HTMLMediaElement|null>, active:boolean) {
  useEffect(()=>{
    const current=media.current;
    if(active && current)return ()=>current.pause();
  },[media,active]);
}

export function usePlayerAudition(
  player:RefObject<PlayerRef|null>, audio:RefObject<HTMLAudioElement|null>,
  request:number|undefined, range:{start:number;end:number}|undefined, active:boolean,
) {
  const lastRequest=useRef<number|undefined>(undefined);
  useEffect(()=>{
    const current=player.current;
    const voice=audio.current;
    if(!active || request===undefined || !range || !current || !voice)return;
    let starting=false;
    let listening=true;
    let buffering=false;
    let failed=false;
    const pauseVoice=()=>voice.pause();
    const sync=(frame:number,playing:boolean,seek=false)=>{
      const time=(frame-range.start)/30;
      if(frame<range.start || frame>=range.end || (Number.isFinite(voice.duration) && time>=voice.duration)){
        pauseVoice();
        return;
      }
      if(seek || Math.abs(voice.currentTime-time)>0.18)voice.currentTime=time;
      if(!playing || !voice.paused || starting || buffering || failed)return;
      starting=true;
      void voice.play().catch((error:unknown)=>{
        if(!listening || (error instanceof DOMException && error.name==="AbortError"))return;
        failed=true;
        if(error instanceof DOMException && error.name==="NotAllowedError"){
          current.pause();
          current.seekTo(range.start);
        }
      }).finally(()=>{starting=false;});
    };
    const onFrame=({detail:{frame}}:FrameEvent)=>sync(frame,current.isPlaying());
    const onSeek=({detail:{frame}}:FrameEvent)=>sync(frame,current.isPlaying(),true);
    const onPlay=()=>{
      failed=false;
      sync(current.getCurrentFrame(),true,true);
    };
    const onWaiting=()=>{buffering=true;pauseVoice();};
    const onResume=()=>{buffering=false;sync(current.getCurrentFrame(),current.isPlaying(),true);};
    current.addEventListener("frameupdate",onFrame);
    current.addEventListener("seeked",onSeek);
    current.addEventListener("play",onPlay);
    current.addEventListener("pause",pauseVoice);
    current.addEventListener("ended",pauseVoice);
    current.addEventListener("waiting",onWaiting);
    current.addEventListener("resume",onResume);
    if(lastRequest.current!==request){
      lastRequest.current=request;
      current.pause();
      current.seekTo(range.start);
      current.play();
    }
    return ()=>{
      listening=false;
      current.removeEventListener("frameupdate",onFrame);
      current.removeEventListener("seeked",onSeek);
      current.removeEventListener("play",onPlay);
      current.removeEventListener("pause",pauseVoice);
      current.removeEventListener("ended",pauseVoice);
      current.removeEventListener("waiting",onWaiting);
      current.removeEventListener("resume",onResume);
      pauseVoice();
    };
  },[active,audio,player,range,request]);
}
