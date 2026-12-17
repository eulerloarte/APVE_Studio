import {useState} from "react";

export function InspectorJson<T>({value,label,parse,change,rows=7}:{value:T;label:string;parse:(input:unknown)=>T;change:(value:T)=>void;rows?:number}) {
  const canonical=JSON.stringify(value,null,2);
  const [draft,setDraft]=useState<{basedOn:string;text:string;error:string}|null>(null);
  const current=draft?.basedOn===canonical ? draft : null;
  return <div className="form-stack">
    <label className="form-field"><span>{label}</span><textarea className="code-field" rows={rows} spellCheck={false} aria-invalid={!!current?.error} value={current?.text ?? canonical} onChange={(event)=>{
      const text=event.currentTarget.value;
      try{
        const parsed=parse(JSON.parse(text) as unknown);
        const serialized=JSON.stringify(parsed,null,2);
        setDraft({basedOn:serialized,text,error:""});
        if(serialized!==canonical)change(parsed);
      }catch(error){
        setDraft({basedOn:canonical,text,error:error instanceof Error ? error.message : "JSON inválido."});
      }
    }}/></label>
    {current?.error && <p className="form-error" role="alert">{current.error}</p>}
  </div>;
}
