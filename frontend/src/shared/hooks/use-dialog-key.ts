import {useEffect} from "react";

export function useDialogEscape(active:boolean,close:()=>void) {
  useEffect(()=>{
    if(!active)return;
    const escape=(event:KeyboardEvent)=>{if(event.key==="Escape")close();};
    window.addEventListener("keydown",escape);
    return ()=>window.removeEventListener("keydown",escape);
  },[active,close]);
}
