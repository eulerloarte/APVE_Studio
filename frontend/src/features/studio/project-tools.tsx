"use client";

import {useState} from "react";
import {useMutation,useQuery,useQueryClient} from "@tanstack/react-query";
import {Save,Workflow,X} from "lucide-react";
import type {CreativePlan} from "@apve/contracts";
import {api,baseUrl,chatGPTLoginUrl,type Project,type ProjectTemplate,type StudioSkin} from "../../shared/api/client.js";
import {useDialogEscape} from "../../shared/hooks/use-dialog-key.js";
import {Button} from "../../shared/ui/button.js";

const presets={
  graphite:{label:"Grafito",accent:"#82efd2"},
  midnight:{label:"Medianoche",accent:"#9ec8ff"},
  plum:{label:"Ciruela",accent:"#f6bff0"},
} satisfies Record<StudioSkin["preset"],{label:string;accent:string}>;

export const defaultSkin:StudioSkin={preset:"graphite",accent:presets.graphite.accent};

export function accentInk(accent:string) {
  const [red=0,green=0,blue=0]=[1,3,5].map((index)=>{
    const channel=Number.parseInt(accent.slice(index,index+2),16)/255;
    return channel<=0.04045 ? channel/12.92 : ((channel+0.055)/1.055)**2.4;
  });
  return red*0.2126+green*0.7152+blue*0.0722>0.179 ? "#080a10" : "#fff";
}

export function Settings({online,project,skin,change,save,busy}:{online:boolean;project:Project;skin:StudioSkin;change:(skin:StudioSkin|null)=>void;save:()=>void;busy:boolean}) {
  const voices=useQuery({queryKey:["voices"],queryFn:api.voices});
  const providers=useQuery({queryKey:["creativeProviders"],queryFn:api.creativeProviders});
  const client=useQueryClient();
  const disconnect=useMutation({
    mutationFn:api.disconnectChatGPT,
    onSuccess:()=>client.invalidateQueries({queryKey:["creativeProviders"]}),
  });
  const data=providers.data;
  const issues=[...new Map([...(data?.codex?.narrative ?? []),...(data?.codex?.audiovisual ?? [])]
    .map((issue)=>[issue.message,issue])).values()];
  const codes=new Set(issues.map((issue)=>issue.code));
  return <section className="library-view">
    <div className="workspace-title"><div><h1>Configuración</h1></div></div>
    <div className="resource-grid settings-grid">
      <section className="resource-card" aria-label="Apariencia de Studio">
        <h2>Apariencia de Studio</h2>
        <p>Tema del proyecto {project.name}</p>
        <label className="form-field"><span>Tema de la interfaz</span><select value={skin.preset} onChange={(event)=>{
          const preset=event.currentTarget.value as StudioSkin["preset"];
          change({preset,accent:presets[preset].accent});
        }}>{Object.entries(presets).map(([id,item])=><option value={id} key={id}>{item.label}</option>)}</select></label>
        <label className="form-field"><span>Color de acento</span><input className="skin-color" type="color" value={skin.accent} onChange={(event)=>change({...skin,accent:event.currentTarget.value})}/></label>
        <div className="form-actions"><Button onClick={()=>change(null)}>Restablecer</Button><Button variant="primary" onClick={save} disabled={busy}><Save size={16}/> Guardar apariencia</Button></div>
      </section>
      <section className="resource-card" aria-label="Voces locales">
        <h2>Voces locales</h2>
        {voices.data?.length ? <ul className="voice-list">{voices.data.map((voice)=><li key={voice.id}><span>{voice.label}</span><small>{voice.available===false ? "No disponible" : "Disponible"}</small></li>)}</ul> : <p className={voices.isError ? "form-error" : "help-text"}>{voices.isPending ? "Consultando voces…" : voices.error?.message ?? "El motor no reporta voces locales."}</p>}
      </section>
      <section className="resource-card" aria-label="Proveedores creativos">
        <h2>Proveedores creativos</h2>
        {providers.isPending && <p>Consultando estado del worker…</p>}
        {providers.isError && <p role="alert">{providers.error.message}</p>}
        {data?.chatGPT && <>
          <p><strong>ChatGPT</strong> · Narrativa · {data.chatGPT.enabled ? "Disponible" : "Requiere atención"}</p>
          <p>{data.chatGPT.message}</p>
          {data.chatGPT.account && <p>Cuenta registrada {data.chatGPT.account}</p>}
          {Boolean(data.chatGPT.models?.length) && <p>{data.chatGPT.models?.length} modelos disponibles para narrativa</p>}
          {data.chatGPT.configured && <div className="form-actions">
            {(!data.chatGPT.enabled && data.chatGPT.authorization!=="authorized") &&
              <form method="post" action={chatGPTLoginUrl} target="_blank" rel="noopener">
                <Button type="submit" variant="primary">
                  {data.chatGPT.authorization==="consent_required" ? "Autorizar uso del plan" : "Continuar con ChatGPT"}
                </Button>
              </form>}
            {(data.chatGPT.authorization==="authorized" || data.chatGPT.authorization==="consent_required") &&
              <Button type="button" onClick={()=>disconnect.mutate()} disabled={disconnect.isPending}>Desconectar ChatGPT</Button>}
            <a href="https://chatgpt.com/#settings/usage" target="_blank" rel="noopener noreferrer">Administrar uso del plan</a>
          </div>}
          {disconnect.isError && <p role="alert">{disconnect.error.message}</p>}
          {disconnect.data?.revoked===false && <p role="status">La sesión local se cerró. Revisa el acceso de APVE en la configuración de ChatGPT para revocarlo allí.</p>}
        </>}
        {data?.defaults && <dl className="setting-list">
          <div><dt>Codex SDK · narrativa y composición</dt><dd>{data.defaults.model ?? "Modelo predeterminado del SDK"}</dd></div>
          <div><dt>Worker narrativo</dt><dd>{data.codex.narrative.length ? "Requiere atención" : "Disponible"}</dd></div>
          <div><dt>Worker audiovisual</dt><dd>{data.codex.audiovisual.length ? "Requiere atención" : "Disponible"}</dd></div>
          <div><dt>Sesión</dt><dd>{codes.has("CODEX_AUTH_REQUIRED") ? "Inicia sesión" : !issues.length || codes.has("CODEX_QUOTA_EXHAUSTED") ? "Verificada" : "Sin verificar"}</dd></div>
          <div><dt>Cuota</dt><dd>{codes.has("CODEX_QUOTA_EXHAUSTED") ? "Agotada" : issues.length ? "Sin verificar" : "Sin bloqueo reportado"}</dd></div>
        </dl>}
        {!!issues.length && <ul>{issues.map((issue)=><li key={issue.message}>{issue.message}</li>)}</ul>}
        <Button type="button" onClick={()=>void providers.refetch()} disabled={providers.isFetching}>Actualizar estado</Button>
        <details>
          <summary>Conectar, reconectar o desconectar Codex</summary>
          <p>Conecta o reconecta desde el entorno del worker con <code>pnpm --filter @apve/creative-worker codex:login</code>.</p>
          <p>Desconecta con <code>pnpm --filter @apve/creative-worker codex:logout</code>.</p>
        </details>
      </section>
    </div>
    <dl className="setting-list"><div><dt>API de producción</dt><dd>{baseUrl}</dd></div><div><dt>Conectividad</dt><dd>{online ? "Disponible" : "Sin conexión"}</dd></div><div><dt>Salida predeterminada</dt><dd>1080 × 1920 · 30 FPS · MP4</dd></div></dl>
  </section>;
}

export function TemplateDialog({project,plan,template,close,saved}:{project:Project;plan:CreativePlan;template:ProjectTemplate|null;close:()=>void;saved:(template:ProjectTemplate)=>void}) {
  const [name,setName]=useState(template?.name ?? plan.title);
  const client=useQueryClient();
  useDialogEscape(true,close);
  const save=useMutation({
    mutationFn:()=>template ? api.saveProjectTemplate(project.id,template.id,name.trim(),plan,template.revision) : api.createProjectTemplate(project.id,name.trim(),plan),
    onSuccess:(item)=>{void client.invalidateQueries({queryKey:["projectTemplates",project.id]});saved(item);},
  });
  return <div className="dialog-shade"><section className="dialog" role="dialog" aria-modal="true" aria-labelledby="template-title">
    <header className="panel-header"><div><Workflow size={17}/><h2 id="template-title">{template ? "Guardar revisión de plantilla" : "Guardar como plantilla"}</h2></div><Button variant="icon" aria-label="Cerrar" onClick={close}><X size={19}/></Button></header>
    <div className="dialog-body"><form className="form-stack" onSubmit={(event)=>{event.preventDefault();save.mutate();}}>
      <p className="help-text">{project.name}{template ? ` · Revisión actual ${template.revision}` : ""}</p>
      <label className="form-field"><span>Nombre de la plantilla</span><input autoFocus maxLength={120} required value={name} onChange={(event)=>setName(event.currentTarget.value)}/></label>
      {save.isError && <p className="form-error" role="alert">{save.error.message}</p>}
      <Button variant="primary" type="submit" disabled={save.isPending||!name.trim()}><Save size={16}/> Guardar plantilla</Button>
    </form></div>
  </section></div>;
}
