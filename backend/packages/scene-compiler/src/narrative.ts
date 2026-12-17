import type {CreativePlan} from "@apve/contracts";

function index<T extends {id:string}>(values:readonly T[]) {
  const mapped = new Map(values.map((item)=>[item.id,item]));
  if(mapped.size!==values.length)throw new Error("El plan narrativo contiene identificadores duplicados.");
  return mapped;
}

function refs(ids:readonly string[], values:ReadonlyMap<string,unknown>) {
  if(ids.some((id)=>!values.has(id)))throw new Error("El plan contiene una referencia narrativa desconocida.");
}

export function verifyNarrative(plan:CreativePlan) {
  const layout=plan.narrativeLayout;
  if(!layout)return;
  const scenes=index(plan.scenes);
  const sources=index(layout.sources);
  const segments=index(layout.segments);
  const textBySource = new Map(layout.sources.flatMap((source)=>source.text===undefined ? [] : [[source.id,[...source.text]]] as const));
  const beats=index(layout.storyBeats);
  const requirements=index(layout.sceneRequirements);
  const datasets=index(plan.datasets ?? []);
  const partsBySource = new Map<string, typeof layout.segments>();
  for(const segment of layout.segments){
    const text = textBySource.get(segment.sourceId);
    if(text===undefined || segment.end>text.length || segment.end<=segment.start
       || text.slice(segment.start,segment.end).join("")!==segment.text){
      throw new Error("El segmento no coincide con el contenido literal de su fuente.");
    }
    const parts = partsBySource.get(segment.sourceId) ?? [];
    parts.push(segment);
    partsBySource.set(segment.sourceId,parts);
  }
  for(const source of sources.values()){
    if(source.kind==="dataset"){
      if(!source.datasetId || !datasets.has(source.datasetId))throw new Error("La fuente de datos no está en el plan.");
      continue;
    }
    const parts=partsBySource.get(source.id) ?? [];
    if(source.text===undefined || parts.some((segment,index)=>segment.start!==(parts[index-1]?.end ?? 0)) ||
       parts.map((part)=>part.text).join("")!==source.text)throw new Error("Los segmentos no reconstruyen su fuente.");
  }
  for(const beat of beats.values()){
    refs(beat.segmentIds,segments);
    refs(beat.datasetIds,datasets);
  }
  for(const requirement of requirements.values()){
    refs(requirement.segmentIds ?? [],segments);
    refs(requirement.storyBeatIds ?? [],beats);
    refs(requirement.datasetIds ?? [],datasets);
  }
  const used=new Set<string>();
  let lastOffset=0;
  const global=sources.get("script");
  for(const scene of scenes.values()){
    const trace=scene.narrativeTrace;
    if(!trace || trace.storyBeatIds.length===0 || trace.requirementIds.length===0)throw new Error("La escena carece de trazabilidad narrativa.");
    refs(trace.storyBeatIds,beats);
    refs(trace.requirementIds,requirements);
    refs(trace.segmentIds,segments);
    refs(scene.intent?.sourceSegmentIds ?? [],segments);
    const localRequirements=trace.requirementIds.map((id)=>requirements.get(id)!);
    const localBeats=new Set(localRequirements.flatMap((item)=>item.storyBeatIds ?? []));
    const localSegments=new Set(trace.storyBeatIds.flatMap((id)=>beats.get(id)!.segmentIds));
    const requiredSegments=new Set(localRequirements.flatMap((item)=>item.segmentIds ?? []));
    const sceneAnchors=new Set((scene.anchors ?? []).map((anchor)=>anchor.id));
    if(localBeats.size!==trace.storyBeatIds.length || trace.storyBeatIds.some((id)=>!localBeats.has(id))
       || requiredSegments.size!==localSegments.size || [...localSegments].some((id)=>!requiredSegments.has(id))
       || trace.segmentIds.some((id)=>!localSegments.has(id))
       || localRequirements.some((item)=>item.anchorIds?.some((id)=>!sceneAnchors.has(id)))){
      throw new Error("Las referencias de escena, beats, requisitos o anclas no coinciden.");
    }
    const spoken=trace.segmentIds.map((id)=>segments.get(id)!);
    if((scene.intent?.silent && trace.delivery!=="silent") || (trace.delivery==="spoken")!==Boolean(spoken.length)
       || spoken.map((part)=>part.text).join("")!==(scene.narration ?? "")){
      throw new Error("El texto de la escena no coincide con sus segmentos narrados.");
    }
    for(const part of spoken){
      if(used.has(part.id) || (global ? part.sourceId!==global.id || part.start!==lastOffset : sources.get(part.sourceId)?.kind!=="scene-narration")){
        throw new Error("El guion se duplicó o cambió de orden entre escenas.");
      }
      used.add(part.id);
      lastOffset=part.end;
    }
    const shot=trace.shots[0];
    if(shot?.camera?.preset!==scene.camera?.preset || shot?.camera?.target!==scene.camera?.target){
      throw new Error("El encuadre del plan narrativo no coincide con la cámara de la escena.");
    }
  }
  for(const segment of segments.values()){
    const kind=sources.get(segment.sourceId)?.kind;
    if((kind==="script" || kind==="scene-narration") && !used.has(segment.id))throw new Error("Hay texto narrativo sin asignar a una escena.");
  }
  for(const fact of layout.dataFacts){
    const table=datasets.get(fact.datasetId);
    if(!table)throw new Error("La evidencia estadística requiere el dataset original.");
    const variables=new Set(table.columns.filter((item)=>item.kind==="number").map((item)=>item.key));
    const periods=new Set(table.columns.filter((item)=>item.kind==="date").map((item)=>item.key));
    if(fact.variableKeys.some((key)=>!variables.has(key)) || fact.periodKeys.some((key)=>!periods.has(key))){
      throw new Error("La evidencia estadística referencia columnas incompatibles.");
    }
    for(const comparison of fact.comparisons){
      const first=table.rows[comparison.firstRow]?.[comparison.valueKey];
      const last=table.rows[comparison.lastRow]?.[comparison.valueKey];
      if(!variables.has(comparison.valueKey) || comparison.firstRow>=comparison.lastRow || typeof first!=="number" || typeof last!=="number" ||
         comparison.direction!==(last>first ? "increase" : last<first ? "decrease" : "unchanged")){
        throw new Error("La comparación narrativa contradice el dataset.");
      }
    }
  }
}
