import {create} from "zustand";
import type {CreativePlan} from "@apve/contracts";

type Mode = "Propiedades"|"Guion"|"Audio";
type View = "studio"|"productions"|"resources"|"templates"|"skills"|"queue"|"analytics"|"settings";
type State = {
  view:View;sceneId:string;inspector:Mode;productionId:string|null;plan:CreativePlan;dirty:boolean;baseline:number;
  setView:(view:View)=>void;select:(id:string)=>void;inspect:(view:Mode)=>void;
  editScene:(id:string,update:(scene:CreativePlan["scenes"][number])=>CreativePlan["scenes"][number])=>void;
  addScene:()=>void;removeScene:(id:string)=>void;replace:(plan:CreativePlan,baseline?:number,productionId?:string|null)=>void;markSaved:(baseline:number,submittedPlan?:CreativePlan)=>void;
};

function editablePlan({narrativeLayout,...plan}:CreativePlan,scenes:CreativePlan["scenes"]):CreativePlan {
  if(!narrativeLayout)return {...plan,scenes};
  return {...plan,scenes:scenes.map(({narrativeTrace,...scene})=>{void narrativeTrace;return scene;})};
}

export function studioStore(defaultPlan:CreativePlan) {
  return create<State>((set)=>({
    view:"studio",sceneId:defaultPlan.scenes[0]?.id ?? "",inspector:"Propiedades",productionId:null,
    plan:defaultPlan,baseline:0,dirty:false,
    setView:(view)=>set({view}),select:(sceneId)=>set({sceneId}),inspect:(inspector)=>set({inspector}),
    editScene:(id,update)=>set((state)=>({plan:editablePlan(state.plan,state.plan.scenes.map((scene)=>scene.id===id ? update(scene) : scene)),dirty:true})),
    addScene:()=>set((state)=>{
      const id=`scene-${crypto.randomUUID()}`;
      return {sceneId:id,dirty:true,plan:editablePlan(state.plan,[...state.plan.scenes,{
        id,targetDurationSeconds:8,narrativePurpose:"Nueva escena",strategy:"composition",
        layers:[{id:"title",componentId:"typography.animated-title",version:"1.0.0",props:{text:"Nueva escena"}}],
        transition:{kind:"fade",durationInFrames:12},
      }])};
    }),
    removeScene:(id)=>set((state)=>{
      if(state.plan.scenes.length<=1)return {};
      const scenes=state.plan.scenes.filter((item)=>item.id!==id);
      return {plan:editablePlan(state.plan,scenes),sceneId:state.sceneId===id ? scenes[0]?.id ?? "" : state.sceneId,dirty:true};
    }),
    replace:(plan,baseline=0,productionId=null)=>set({plan,sceneId:plan.scenes[0]?.id ?? "",baseline,productionId,dirty:false,view:"studio",inspector:"Propiedades"}),
    markSaved:(baseline,submittedPlan)=>set((state)=>({baseline,dirty:submittedPlan!==undefined&&state.plan!==submittedPlan})),
  }));
}
