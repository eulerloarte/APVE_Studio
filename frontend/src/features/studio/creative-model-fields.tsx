import {parseContract,type ContractTypes} from "@apve/contracts";
import type {ChatGPTModel} from "../../shared/api/client.js";

const effortLabels:Record<string,string>={
  none:"Sin razonamiento",minimal:"Mínimo",low:"Bajo",medium:"Medio",high:"Alto",
  xhigh:"Muy alto",max:"Máximo",
};

type Selection = "chatgpt-narrative-settings"|"codex-model-selection";

export function CreativeModelFields<Name extends Selection>({contract,models,settings,change,disabled,defaultModel}:{
  contract:Name;models:ChatGPTModel[];settings:ContractTypes[Name]|undefined;
  change:(settings:ContractTypes[Name])=>void;disabled?:boolean;defaultModel?:string|undefined;
}) {
  const codex=contract==="codex-model-selection";
  const selected=models.find((model)=>model.slug===settings?.model);
  const effort=settings?.reasoningEffort;
  const defaultEffort=selected?.defaultReasoningEffort;
  return <div className="form-columns">
    <label className="form-field"><span>{codex ? "Modelo de Codex SDK" : "Modelo narrativo"}</span>
      <select value={settings?.model ?? ""} disabled={disabled || !models.length} onChange={(event)=>{
        const model=models.find(({slug})=>slug===event.currentTarget.value);
        if(model)change(parseContract(contract,{
          model:model.slug,...(effort && model.reasoningEfforts.includes(effort) ? {reasoningEffort:effort} : {}),
        }));
      }}>
        <option value="" disabled>{codex ? defaultModel ?? "Predeterminado del SDK" : "Selecciona un modelo"}</option>
        {settings && !selected && <option value={settings.model} disabled>{settings.model} · {models.length ? "fuera del catálogo" : "guardado"}</option>}
        {models.map((model)=><option key={model.slug} value={model.slug}>{model.displayName}</option>)}
      </select>
    </label>
    <label className="form-field"><span>{codex ? "Nivel de razonamiento de Codex SDK" : "Nivel de razonamiento"}</span>
      <select value={effort ?? ""} disabled={disabled || !selected?.reasoningEfforts.length} onChange={(event)=>{
        if(!selected)return;
        const value=event.currentTarget.value;
        change(parseContract(contract,{
          model:selected.slug,...(value ? {reasoningEffort:value} : {}),
        }));
      }}>
        <option value="">Predeterminado del modelo{defaultEffort ? ` (${effortLabels[defaultEffort] ?? defaultEffort})` : ""}</option>
        {effort && !selected?.reasoningEfforts.includes(effort) && <option value={effort} disabled>{effortLabels[effort] ?? effort} · no disponible</option>}
        {selected?.reasoningEfforts.map((level)=><option key={level} value={level}>{effortLabels[level] ?? level}</option>)}
      </select>
    </label>
  </div>;
}
