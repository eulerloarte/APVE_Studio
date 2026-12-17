import type {ChangeEvent} from "react";
import {assertTemplateParameters,parseContract,type JsonObject,type JsonValue,type TemplateProfile} from "@apve/contracts";

export function schemaObject(value:JsonValue|undefined):JsonObject {
  return value && typeof value==="object" && !Array.isArray(value) ? value : {};
}

export function readTemplateParameters(profile:TemplateProfile, fields:Record<string,string>, enforce:boolean):JsonObject {
  const required=Array.isArray(profile.parameterSchema.required) ? profile.parameterSchema.required : [];
  const result:JsonObject={};
  for(const [key,property] of Object.entries(schemaObject(profile.parameterSchema.properties))){
    const schema=schemaObject(property);
    const title=String(schema.title ?? key);
    const text=fields[key] ?? "";
    if(!text.trim()){
      if(enforce && (required.includes(key) || text.length>0))throw new Error(`Completa «${title}».`);
      continue;
    }
    if(schema.type==="number" || schema.type==="integer"){
      const number=Number(text);
      if(!Number.isFinite(number) || (schema.type==="integer" && !Number.isInteger(number)))throw new Error(`«${title}» requiere un número válido.`);
      result[key]=number;
    }else if(schema.type==="boolean"){
      result[key]=text==="true";
    }else if(schema.type==="array" && schemaObject(schema.items).type==="string"){
      result[key]=text.split(/\r?\n/);
    }else if(schema.type==="object" || schema.type==="array"){
      try{result[key]=JSON.parse(text) as JsonValue;}
      catch{throw new Error(`«${title}» requiere JSON válido.`);}
    }else result[key]=text;
  }
  if(enforce)assertTemplateParameters(profile,result);
  return result;
}

export function readDatasetArray(text:string){
  let value:unknown;
  try{value=JSON.parse(text);}
  catch{throw new Error("El dataset debe estar en JSON válido.");}
  if(!Array.isArray(value))throw new Error("Introduce un array JSON de datasets.");
  return value.map((entry)=>parseContract("dataset",entry));
}

export function templateParameterFields(values:JsonObject|undefined|null,profile:TemplateProfile|undefined|null):Record<string,string>{
  const properties=schemaObject(profile?.parameterSchema.properties);
  return Object.fromEntries(Object.entries(values ?? {}).map(([key,value])=>{
    const field=schemaObject(properties[key]);
    return [key,Array.isArray(value) && schemaObject(field.items).type==="string" ? value.join("\n")
      : typeof value==="string" ? value : JSON.stringify(value)];
  }));
}

export function TemplateFields({profile,fields,change}:{profile:TemplateProfile;fields:Record<string,string>;change:(id:string,value:string)=>void}){
  const required=Array.isArray(profile.parameterSchema.required) ? profile.parameterSchema.required : [];
  return <>
    <p className="help-text">{profile.styleProfile}. Capacidades: {profile.capabilities.join(", ")}.</p>
    <p className="help-text">Propiedades fijas: {profile.fixed.join(", ")}.</p>
    {profile.restrictions.map((text)=><p className="help-text" key={text}>{text}</p>)}
    {Object.entries(schemaObject(profile.parameterSchema.properties)).map(([key,property])=>{
      const schema=schemaObject(property);
      const attrs={value:fields[key] ?? "",onChange:(event:ChangeEvent<HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement>)=>change(key,event.target.value)};
      const ordered=Array.isArray(schema.enum) ? schema.enum : schema.type==="boolean" ? ["true","false"] : null;
      const limits={
        min:typeof schema.minimum==="number" ? schema.minimum : undefined,
        max:typeof schema.maximum==="number" ? schema.maximum : undefined,
      };
      const lines=schema.type==="array" && schemaObject(schema.items).type==="string";
      const structured=schema.type==="array" || schema.type==="object";
      return <label className="form-field" key={key}>
        <span>{String(schema.title ?? key)}{required.includes(key) ? " · Obligatorio" : ""}{profile.substitutable.includes(key) ? " · Sustituible" : ""}</span>
        {ordered ? <select {...attrs}><option value="">{schema.default===undefined ? "Seleccionar" : `Predeterminado · ${String(schema.default)}`}</option>
          {ordered.map((option)=><option key={String(option)} value={String(option)}>{String(option)}</option>)}</select>
          : structured || key.endsWith(".narration") ? <textarea {...attrs} rows={3}
            maxLength={typeof schema.maxLength==="number" ? schema.maxLength : undefined}
            placeholder={lines ? "Una línea por entrada" : structured ? "JSON" : undefined}/>
          : <input {...attrs} type={schema.type==="number" || schema.type==="integer" ? "number" : "text"}
            step={schema.type==="number" ? "any" : undefined} {...limits}
            maxLength={typeof schema.maxLength==="number" ? schema.maxLength : undefined}
            placeholder={typeof schema.default==="number" ? String(schema.default) : undefined}/>}
        {typeof schema.description==="string" && <small>{schema.description}</small>}
        {structured && !lines && Array.isArray(schemaObject(schema.items).required) &&
          <small>Campos de cada elemento: {(schemaObject(schema.items).required as JsonValue[]).join(", ")}.</small>}
      </label>;
    })}
  </>;
}
