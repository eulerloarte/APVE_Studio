import {useEffect} from "react";
import {validateContract,type ProductionEvent} from "@apve/contracts";
import {api} from "../api/client.js";

export function useProductionEvents(productionId:string|null, receive:(event:ProductionEvent)=>void) {
  useEffect(()=>{
    if(!productionId)return;
    const feed=api.events(productionId);
    feed.onmessage=(message:MessageEvent<string>)=>{
      try {
        const event:unknown=JSON.parse(message.data);
        if(validateContract("production-event",event)&&event.productionId===productionId)receive(event);
      } catch { /* The production query still polls independently of SSE. */ }
    };
    return ()=>feed.close();
  },[productionId,receive]);
}

export function useServerPlanRefresh(refresh:()=>Promise<void>) {
  useEffect(()=>{void refresh();},[refresh]);
}
