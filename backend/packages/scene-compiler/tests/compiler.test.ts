import {readFileSync} from "node:fs";
import {describe,expect,it} from "vitest";
import fc from "fast-check";
import {parseContract,type CaptionTrack,type CreativePlan,type WordAlignment,type AudioManifest} from "@apve/contracts";
import {compilePlan,CompileError,snapshotBuiltins,timeFrame,validateCompiled} from "../src/index.js";

const fixture = parseContract("creative-plan",JSON.parse(readFileSync(new URL("../../../examples/technology-motion.json",import.meta.url),"utf8")));
const version="1.0.0" as const;

function intervalInputs() {
  const plan:CreativePlan={schemaVersion:version,title:"Prueba",narrative:"Prueba",scenes:[{
    id:"s1",narrativePurpose:"Mostrar palabra repetida",strategy:"composition",targetDurationSeconds:3,narration:"Ahora, ahora sí.",
    layers:[{id:"card",componentId:"typography.animated-title",version,props:{text:"Ahora"}}],
    anchors:[{schemaVersion:version,id:"event-1",segmentId:"s1",startWordId:"s1-w2",edge:"start",offsetUs:0,target:"card",event:"show"}],
  }]};
  const asset=(id:string)=>({id,uri:`fixtures/${id}`,sha256:"0".repeat(64)});
  const alignment:WordAlignment={schemaVersion:version,id:"align",language:"es",audioHash:"0".repeat(64),durationUs:3_000_000,diagnostics:[],
    segments:[{schemaVersion:version,id:"s1",text:"Ahora, ahora sí.",startUs:0,endUs:3_000_000}],
    words:[
      {wordId:"s1-w1",segmentId:"s1",position:0,original:"Ahora,",normalized:"ahora",startUs:260_000,endUs:640_000,status:"aligned",provenance:"test"},
      {wordId:"s1-w2",segmentId:"s1",position:1,original:"ahora",normalized:"ahora",startUs:1_010_000,endUs:1_550_000,status:"aligned",provenance:"test"},
      {wordId:"s1-w3",segmentId:"s1",position:2,original:"sí.",normalized:"sí",startUs:2_050_000,endUs:2_360_000,status:"aligned",provenance:"test"},
    ]};
  const captions:CaptionTrack={schemaVersion:version,id:"captions",language:"es",alignmentId:"align",cues:[
    {id:"cue",wordIds:["s1-w1","s1-w2","s1-w3"],text:"Ahora, ahora sí.",startUs:260_000,endUs:2_360_000},
  ]};
  const manifest:AudioManifest={schemaVersion:version,id:"manifest",source:asset("source"),voice:asset("voice"),durationUs:3_000_000,
    sampleRate:48_000,channels:1,language:"es",method:"forced",alignment:asset("align"),captions:asset("captions"),diagnostics:[]};
  return {plan,narration:{manifest,alignment,captions}};
}

describe("scene compiler",() => {
  it("reproduces the same source hash, resource snapshot and half-open frames",() => {
    const one=compilePlan(fixture);
    const two=compilePlan(structuredClone(fixture));
    expect(two).toEqual(one);
    expect(one.durationInFrames).toBe(2400);
    expect(one.tracks[0]?.clips.every((clip)=>clip.startFrame+clip.durationInFrames<=2400)).toBe(true);
    expect(one.registrySnapshot).toEqual(snapshotBuiltins());
  });

  it("rejects incompatible snapshots, unknown properties and executable data",() => {
    const registry=snapshotBuiltins();
    registry.resources[0]!.contentHash="0".repeat(64);
    expect(()=>compilePlan(fixture,{registry})).toThrowError(CompileError);
    const invalid=structuredClone(fixture);
    invalid.scenes[0]!.layers[0]!.props.style="position:fixed";
    expect(()=>compilePlan(invalid)).toThrow(/Propiedades inválidas/);
    const compiled=compilePlan(fixture);
    compiled.tracks[0]!.clips[0]!.durationInFrames=compiled.durationInFrames+1;
    expect(()=>validateCompiled(compiled)).toThrowError(CompileError);
  });

  it("compiles the static camera alias without editing the stored plan", () => {
    const plan=structuredClone(fixture);
    const scene=plan.scenes[0]!;
    scene.camera={preset:"static",target:scene.id};

    const compiled=compilePlan(plan);
    expect(compiled.tracks[0]?.clips[0]?.camera).toEqual({preset:"camera.fixed",target:scene.id});
    expect(scene.camera.preset).toBe("static");
    scene.camera.preset="unknown-camera";
    expect(()=>compilePlan(plan)).toThrow(/Cámara no aprobada/);
  });

  it("uses the stable ID of a repeated word and rejects a missing timestamp",() => {
    const {plan,narration}=intervalInputs();
    const result=compilePlan(plan,{narration});
    expect(result.tracks[0]?.clips[0]?.events?.[0]).toMatchObject({frame:30,source:"word",target:"card"});
    Object.assign(narration.alignment.words[1]!,{status:"unaligned",startUs:null,endUs:null});
    expect(()=>compilePlan(plan,{narration})).toThrow(/requiere alineación/);
    plan.scenes[0]!.anchors![0]!.fallback="segment";
    expect(compilePlan(plan,{narration}).tracks[0]?.clips[0]?.events?.[0]).toMatchObject({frame:0,source:"segment"});
  });

  it("places a final narration and its fade after a silent introduction",()=>{
    const {plan,narration}=intervalInputs();
    const voiced=plan.scenes[0]!;
    voiced.targetDurationSeconds=8;
    voiced.transition={kind:"fade",durationInFrames:12};
    plan.scenes.unshift({id:"intro",narrativePurpose:"Introducción",strategy:"composition",targetDurationSeconds:75,layers:voiced.layers});
    const result=compilePlan(plan,{narration});
    const final=result.tracks[0]?.clips.find((clip)=>clip.id==="s1:card");
    expect(final).toMatchObject({startFrame:2250,durationInFrames:240,transition:{kind:"fade",durationInFrames:12},events:[{frame:2280}]});
    expect(result.durationInFrames).toBe(2490);
    expect(result.tracks.find((track)=>track.kind==="audio")?.clips).toMatchObject([{startFrame:2250,sourceStartFrame:0,durationInFrames:90}]);
    const captions=result.tracks.find((track)=>track.kind==="captions")?.clips[0];
    expect(captions?.captions?.cues[0]).toMatchObject({startUs:75_260_000,endUs:77_360_000});
    expect(captions?.props?.words).toContainEqual({id:"s1-w2",text:"ahora",startUs:76_010_000,endUs:76_550_000});
  });

  it("splits a caption across a silent scene without moving a word into the gap",()=>{
    const {plan,narration}=intervalInputs();
    const first=plan.scenes[0]!;
    first.targetDurationSeconds=2;
    first.narration="Ahora, ahora";
    const spacer:CreativePlan["scenes"][number]={id:"gap",narrativePurpose:"Pausa visual",strategy:"composition",targetDurationSeconds:4,layers:first.layers};
    plan.scenes.push(spacer,{...spacer,id:"s2",targetDurationSeconds:2,narration:"sí."});
    narration.alignment.segments[0]!.endUs=1_550_000;
    narration.alignment.segments.push({schemaVersion:version,id:"s2",text:"sí.",startUs:2_050_000,endUs:2_360_000});
    narration.alignment.words[2]!.segmentId="s2";
    const result=compilePlan(plan,{narration});
    expect(result.tracks.find((track)=>track.kind==="audio")?.clips).toMatchObject([
      {startFrame:0,sourceStartFrame:0,durationInFrames:54},{startFrame:180,sourceStartFrame:54,durationInFrames:36},
    ]);
    expect(result.tracks.find((track)=>track.kind==="captions")?.clips[0]?.captions?.cues).toMatchObject([
      {text:"Ahora, ahora",startUs:260_000,endUs:1_550_000},{text:"sí.",startUs:6_250_000,endUs:6_560_000},
    ]);
  });

  it("uses the numeric value and unit from the referenced dataset", () => {
    const plan=structuredClone(fixture);
    const chart=plan.scenes[2]!.layers[1]!;
    plan.datasets=[{schemaVersion:version,id:"work",title:"Entradas",source:{name:"Libro de operaciones"},
      columns:[{key:"zone",label:"Zona",kind:"category"},{key:"value",label:"Resultado",kind:"number",unit:"tareas"}],
      rows:[{zone:"Sur",value:23},{zone:"Norte",value:38}],
    }];
    chart.props={dataset:{id:"work",labelKey:"zone",valueKey:"value",rowIndices:[1,0]}};
    const dsl=compilePlan(plan);
    const props=dsl.tracks[0]?.clips.find((clip)=>clip.id==="datos:chart")?.props;
    expect(props).toMatchObject({unit:"tareas",source:"Libro de operaciones",data:[{label:"Norte",value:38},{label:"Sur",value:23}]});
    chart.props.unit="soles";
    expect(()=>compilePlan(plan)).toThrow(/unidad/);
  });

  it("keeps an executable review candidate out of the default registry", () => {
    const plan=parseContract("creative-plan",JSON.parse(readFileSync(new URL("../../../examples/notification-review.json",import.meta.url),"utf8")));
    expect(()=>compilePlan(plan)).toThrow(/recurso no está congelado/);
    const approved=snapshotBuiltins(true);
    expect(compilePlan(plan,{registry:approved}).tracks[0]?.clips.some((clip)=>clip.component?.componentId==="interface.notification-banner")).toBe(true);
    expect(snapshotBuiltins().id).toBe("registry-1cd9761bc678deff1bcb973ad1afdc45a7af88be3c054f5c2367cd3f205b55ee");
  });
});

it("quantizes absolute time without accumulated rounding and uses half-up at ties",() => {
  expect(timeFrame(50_000,30,"nearest")).toBe(2);
  expect(timeFrame(33_333,30,"floor")).toBe(0);
  expect(timeFrame(33_334,30,"ceil")).toBe(2);
  fc.assert(fc.property(fc.integer({min:0,max:2_000_000_000}),fc.integer({min:1,max:120}),(us,fps)=>{
    const low=timeFrame(us,fps,"floor"),middle=timeFrame(us,fps,"nearest"),high=timeFrame(us,fps,"ceil");
    return low<=middle&&middle<=high&&high-low<=1;
  }));
});
