import {useEffect,useLayoutEffect,useRef,useState,useSyncExternalStore} from "react";

type SaveStatus="idle"|"pending"|"saving"|"saved"|"error";
type SaveState={status:SaveStatus;error:string|null};
type Work<T>={snapshot:T;dueAt:number};

export function createAutosave<T>(save:(snapshot:T)=>Promise<void>,delayMs:number) {
  const listeners=new Set<()=>void>();
  let state:SaveState={status:"idle",error:null};
  let pending:Work<T>|null=null;
  let inFlight:Promise<boolean>|null=null;
  let timer:ReturnType<typeof setTimeout>|undefined;
  let active=false;

  function report(status:SaveStatus,error:string|null=null) {
    if(state.status===status && state.error===error)return;
    state={status,error};
    listeners.forEach((listener)=>listener());
  }

  function clearTimer() {
    clearTimeout(timer);
    timer=undefined;
  }

  function schedule() {
    clearTimer();
    if(active && pending && !inFlight){
      timer=setTimeout(()=>void write(),Math.max(0,pending.dueAt-Date.now()));
    }
  }

  function write():Promise<boolean> {
    if(inFlight)return inFlight;
    if(!pending)return Promise.resolve(true);
    clearTimer();
    const next=pending;
    pending=null;
    inFlight=Promise.resolve().then(()=>save(next.snapshot)).then(
      ()=>{
        inFlight=null;
        report(pending ? "pending" : "saved");
        schedule();
        return true;
      },
      (error:unknown)=>{
        inFlight=null;
        const newer=pending!==null;
        pending??=next;
        report("error",error instanceof Error ? error.message : "No se pudieron guardar los cambios.");
        if(newer)schedule();
        return false;
      },
    );
    report("saving");
    return inFlight;
  }

  return {
    subscribe:(listener:()=>void)=>{
      listeners.add(listener);
      return ()=>{listeners.delete(listener);};
    },
    getSnapshot:()=>state,
    enqueue:(snapshot:T)=>{
      pending={snapshot,dueAt:Date.now()+delayMs};
      report(inFlight ? "saving" : "pending");
      schedule();
    },
    async flush() {
      while(pending || inFlight){
        if(!await write())return false;
      }
      return true;
    },
    start:()=>{
      active=true;
      if(state.status==="pending")schedule();
    },
    stop:()=>{
      active=false;
      clearTimer();
    },
  };
}

export function useAutosave<T>(save:(snapshot:T)=>Promise<void>,delayMs=500) {
  const saveRef=useRef(save);
  useLayoutEffect(()=>{saveRef.current=save;},[save]);
  const [queue]=useState(()=>createAutosave((snapshot:T)=>saveRef.current(snapshot),delayMs));
  const state=useSyncExternalStore(queue.subscribe,queue.getSnapshot,queue.getSnapshot);

  useEffect(()=>{
    queue.start();
    return queue.stop;
  },[queue]);

  const hasPending=state.status==="pending" || state.status==="saving" || state.status==="error";
  useEffect(()=>{
    if(!hasPending)return;
    const protectPending=(event:BeforeUnloadEvent)=>event.preventDefault();
    window.addEventListener("beforeunload",protectPending);
    return ()=>window.removeEventListener("beforeunload",protectPending);
  },[hasPending]);

  return {...state,enqueue:queue.enqueue,flush:queue.flush};
}
