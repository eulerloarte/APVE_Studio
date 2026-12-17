import {parseContract,type CreativePlan,type ProductionBrief} from "@apve/contracts";
import type {NewBrief,ProjectTemplate,Template,Voice} from "../../shared/api/client.js";

export const sceneNarration=(plan:CreativePlan)=>plan.scenes.some((scene)=>!!scene.narration?.trim());

export function templateReference(id:string,authored?:ProjectTemplate,builtin?:Template):ProductionBrief["template"] {
  if(authored)return {componentId:authored.id,version:`${authored.revision}.0.0`};
  return builtin?.id===id ? {componentId:builtin.id,version:builtin.version} : undefined;
}

export function briefForRender(plan:CreativePlan,draftVoice:string|null|undefined,voices:Voice[]):NewBrief {
  parseContract("creative-plan",plan);
  const audioMode=draftVoice || sceneNarration(plan) ? "generated" : "none";
  const voiceId=audioMode==="generated"
    ? draftVoice || voices.find((item)=>item.available!==false)?.id || voices[0]?.id
    : undefined;
  if(audioMode==="generated" && !voiceId)throw new Error("Selecciona un perfil de voz local en Audio.");
  const brief:NewBrief={
    schemaVersion:"1.0.0",mode:"MANUAL",topic:plan.title,objective:"Comunicar la historia",
    audience:"Público general",language:"es",audioMode,
    targetDurationSeconds:Math.min(3600,plan.scenes.reduce((seconds,scene)=>seconds+scene.targetDurationSeconds,0)),
    ...(voiceId ? {voiceProfileId:voiceId} : {}),...(plan.datasets ? {datasets:plan.datasets} : {}),
  };
  parseContract("production-brief",brief);
  return brief;
}
