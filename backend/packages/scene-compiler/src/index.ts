import {sha256} from "@noble/hashes/sha2.js";
import {bytesToHex, utf8ToBytes} from "@noble/hashes/utils.js";
import {
  assertContract, type AudioManifest, type CaptionTrack, type CinematicPlan, type CompiledVideoDSL, type CreativePlan, type RegistrySnapshot, type WordAlignment,
} from "@apve/contracts";
import {listDefinitions, validateProps} from "@apve/component-registry/catalog";
import {fingerprint} from "@apve/component-registry/fingerprints";
import {datasetProps} from "./datasets.js";
import {mixedNarrationTimeline,placeMixedCaptions,type TimedWord} from "./narration-timeline.js";
import {verifyNarrative} from "./narrative.js";
import {timeFrame} from "./timing.js";
import {cinematicCuts,CinematicTimingError} from "./cinematic-timing.js";

export {timeFrame} from "./timing.js";
export {datasetProps} from "./datasets.js";
export {verifyNarrative} from "./narrative.js";
export {CinematicTimingError} from "./cinematic-timing.js";
type Scene = CreativePlan["scenes"][number];
type Selection = Scene["layers"][number];
type Track = CompiledVideoDSL["tracks"][number];
type Clip = Track["clips"][number];
type Event = NonNullable<Clip["events"]>[number];
type Anchor = NonNullable<Scene["anchors"]>[number];
const epoch = "1970-01-01T00:00:00Z";
const version = "1.0.0" as const;
const rendererVersion = "4.0.547";
// The original render paths are unchanged by the additive registration of the 1.1 component.
const publishedFingerprint = "70e977c4aea8bef3f382127c7ced8feb931243a458b2b16c8c992be08344bcac";
const cameraPresets = new Set(["camera.orbit","camera.dolly-forward","camera.pan","camera.zoom","camera.fixed"]);
const supportedEvents = new Set(["show","emphasize","count","action","camera","transition"]);

export function canonical(input: unknown): string {
  if (Array.isArray(input)) return `[${input.map(canonical).join(",")}]`;
  if (input !== null && typeof input === "object") {
    const entries = Object.entries(input).filter(([,value]) => value !== undefined).sort(([a],[b]) => a < b ? -1 : a > b ? 1 : 0);
    return `{${entries.map(([key,value]) => `${JSON.stringify(key)}:${canonical(value)}`).join(",")}}`;
  }
  return JSON.stringify(input) ?? "null";
}
export const contentHash = (input: unknown) => bytesToHex(sha256(utf8ToBytes(canonical(input))));

export function snapshotBuiltins(includeForReview = false): RegistrySnapshot {
  const resources = listDefinitions().filter((item)=>includeForReview || !item.review).map(({id, version: resourceVersion, schema, actions}) => ({
    resourceId:id, version:resourceVersion, contentHash:contentHash({fingerprint:resourceVersion==="1.0.0" ? publishedFingerprint : fingerprint, id, resourceVersion, schema, actions}),
  })).sort((a,b) => a.resourceId < b.resourceId ? -1 : a.resourceId > b.resourceId ? 1 : 0);
  return {schemaVersion:version, id:`registry-${contentHash(resources)}`, createdAt:epoch, resources};
}

export class CompileError extends Error {
  constructor(readonly code: string, message: string, readonly subject?: string) {
    super(message);
    this.name = "CompileError";
  }
}

type Narration = {manifest:AudioManifest; alignment:WordAlignment; captions?:CaptionTrack};
type Options = {width?:number;height?:number;fps?:number;seed?:number;registry?:RegistrySnapshot;narration?:Narration;cinematic?:CinematicPlan};
type Environment = {alignment?:WordAlignment;fps:number;startFrame:number;endFrame:number;frameShift?:number};

function resolveAnchor(anchor: Anchor, {alignment,fps,startFrame,endFrame,frameShift=0}: Environment): Event {
  const segment = alignment?.segments.find((row) => row.id === anchor.segmentId);
  const first = alignment?.words.find((word) => word.wordId === anchor.startWordId && word.segmentId === anchor.segmentId);
  const last = anchor.endWordId
    ? alignment?.words.find((word) => word.wordId === anchor.endWordId && word.segmentId === anchor.segmentId)
    : first;
  if (!supportedEvents.has(anchor.event)) throw new CompileError("ANCHOR_EVENT", `Evento no disponible: ${anchor.event}`, anchor.id);
  if (anchor.event === "camera" && !cameraPresets.has(String(anchor.parameters?.preset))) throw new CompileError("CAMERA", "La cámara del evento no está disponible", anchor.id);
  if (anchor.event === "transition" && !["fade","slide","wipe"].includes(String(anchor.parameters?.kind))) throw new CompileError("ANCHOR_EVENT", "La transición del evento no está disponible", anchor.id);
  if (first && last && last.position < first.position) throw new CompileError("ANCHOR_ORDER","El rango de palabras está invertido",anchor.id);
  const precise = first?.status === "aligned" && last?.status === "aligned";
  const time = precise ? (anchor.edge === "start" ? first.startUs : last.endUs) : null;
  const fallback = anchor.fallback === "segment" ? (anchor.edge === "start" ? segment?.startUs : segment?.endUs) : null;
  const position = time ?? fallback;
  if (position === null || position === undefined) throw new CompileError("ANCHOR_UNALIGNED", "La palabra requiere alineación o revisión manual", anchor.id);
  const adjusted = position + anchor.offsetUs;
  if (adjusted < 0) throw new CompileError("ANCHOR_BOUNDS", "El evento precede al audio", anchor.id);
  const frame = timeFrame(adjusted,fps,"nearest")+frameShift;
  if (frame < startFrame || frame >= endFrame) throw new CompileError("ANCHOR_BOUNDS", "El evento sale del intervalo de la escena",anchor.id);
  return {frame,target:anchor.target,event:anchor.event,anchorId:anchor.id,source:time === null ? "segment" : "word",...(anchor.parameters ? {parameters:anchor.parameters} : {})};
}

function validateNarration({manifest,alignment,captions}: Narration) {
  assertContract("audio-manifest",manifest);
  assertContract("word-alignment",alignment);
  if (captions) assertContract("caption-track",captions);
  if (manifest.voice.sha256 !== alignment.audioHash || manifest.durationUs !== alignment.durationUs
      || manifest.alignment.id !== alignment.id || manifest.captions?.id !== captions?.id || (captions?.alignmentId && captions.alignmentId !== alignment.id)) {
    throw new CompileError("AUDIO_REFERENCES","La narración, alineación y subtítulos no corresponden al mismo audio");
  }
  const ids = new Set<string>();
  const segments = new Map(alignment.segments.map((segment) => [segment.id,segment]));
  if (segments.size !== alignment.segments.length) throw new CompileError("AUDIO_DUPLICATE","Segmento duplicado");
  for (const segment of segments.values()) {
    if (segment.startUs !== null && segment.endUs !== null && (segment.startUs >= segment.endUs || segment.endUs > alignment.durationUs)) throw new CompileError("AUDIO_BOUNDS","Segmento fuera de audio",segment.id);
  }
  for(const word of alignment.words) {
    if (ids.has(word.wordId)) throw new CompileError("AUDIO_DUPLICATE","Palabra duplicada",word.wordId);
    ids.add(word.wordId);
    const segment = segments.get(word.segmentId);
    if (!segment || (word.startUs !== null && word.endUs !== null && (word.startUs >= word.endUs || word.endUs > alignment.durationUs || (segment.startUs !== null && word.startUs < segment.startUs) || (segment.endUs !== null && word.endUs > segment.endUs)))) {
      throw new CompileError("AUDIO_BOUNDS","Palabra fuera de los límites de su segmento",word.wordId);
    }
  }
  let priorEnd = 0;
  for(const cue of captions?.cues ?? []) {
    if (cue.startUs < priorEnd || cue.startUs >= cue.endUs || cue.endUs > alignment.durationUs || cue.wordIds.some((id) => !ids.has(id))) {
      throw new CompileError("CAPTION_BOUNDS","Subtítulo superpuesto o fuera de la narración",cue.id);
    }
    priorEnd = cue.endUs;
  }
}

function captionWords({alignment,captions}: Narration): TimedWord[] {
  const words = new Map(alignment.words.map((word) => [word.wordId,word]));
  const displayed = new Map<string,string>();
  for (const cue of captions?.cues ?? []) {
    const positions: number[] = [];
    let from = 0;
    for (const id of cue.wordIds) {
      const word = words.get(id);
      const index = word ? cue.text.indexOf(word.original,from) : -1;
      if (index < 0 || !word) break;
      positions.push(index);
      from = index + word.original.length;
    }
    if (positions.length !== cue.wordIds.length) continue;
    // Preserve punctuation and spacing from the display cue while the same IDs drive timing.
    const separators = positions.slice(1).map((position) => cue.text.lastIndexOf(" ",position-1));
    if (separators.some((position,index) => position <= (positions[index] ?? 0))) continue;
    cue.wordIds.forEach((id,index) => displayed.set(id,cue.text.slice((separators[index-1] ?? -1)+1,separators[index] ?? cue.text.length)));
  }
  return alignment.words.flatMap((word)=>word.startUs===null || word.endUs===null ? [] : [{
    id:word.wordId,text:displayed.get(word.wordId) ?? word.original,startUs:word.startUs,endUs:word.endUs,
  }]);
}

function sceneClips(scene: Scene, selections: Selection[], startFrame:number,endFrame:number, snapshot:RegistrySnapshot, events:Event[], fps:number): Clip[] {
  const picked = new Set<string>();
  const durationInFrames = endFrame - startFrame;
  const transition = scene.transition;
  if (transition && transition.durationInFrames >= durationInFrames) throw new CompileError("TRANSITION_BOUNDS","La transición ocupa toda la escena",scene.id);
  const camera = scene.camera?.preset === "static" ? {...scene.camera, preset:"camera.fixed"} : scene.camera;
  if(camera && !cameraPresets.has(camera.preset)) throw new CompileError("CAMERA","Cámara no aprobada",scene.id);
  const clips = selections.map((selection,i) => {
    const selectionId = selection.id ?? `layer-${i + 1}`;
    if (picked.has(selectionId)) throw new CompileError("LAYER_DUPLICATE","Identificador de capa duplicado",selectionId);
    picked.add(selectionId);
    const definition = validateProps(selection, selection.props);
    if (!snapshot.resources.some((row) => row.resourceId === selection.componentId && row.version === selection.version)) throw new CompileError("RESOURCE_MISSING","El recurso no está congelado en el registro",selection.componentId);
    const actions: Event[] = (selection.actions ?? []).map((action,i) => {
      if (!definition.actions.includes(action.id)) throw new CompileError("ACTION","Acción no admitida por el recurso",action.id);
      const frame = startFrame + timeFrame(action.offsetUs ?? 0,fps,"nearest");
      if (frame >= endFrame) throw new CompileError("ACTION_BOUNDS","La acción sale de la escena",action.id);
      return {frame,target:selectionId,event:"action",anchorId:`action-${i + 1}`,source:"segment",parameters:{...action.parameters,action:action.id}};
    });
    const layerEvents = [...actions,...events.filter((event) => event.target === selectionId || event.target === scene.id)].sort((a,b) => a.frame-b.frame);
    const eventKeys = new Set<string>();
    for (const event of layerEvents) {
      const key = `${event.event}:${event.frame}`;
      if (eventKeys.has(key)) throw new CompileError("EVENT_COLLISION","Eventos incompatibles en un mismo fotograma",event.anchorId);
      eventKeys.add(key);
      if (event.event === "action" && event.target !== scene.id && !definition.actions.includes(String(event.parameters?.action))) throw new CompileError("ACTION","Acción no admitida por el recurso",event.anchorId);
      if (event.event === "camera" && !cameraPresets.has(String(event.parameters?.preset))) throw new CompileError("CAMERA","Cámara del evento no aprobada",event.anchorId);
    }
    return {
      id:`${scene.id}:${selectionId}`,startFrame,durationInFrames,layer:selection.layer ?? i,
      component:{componentId:selection.componentId,version:selection.version},props:selection.props,
      ...(camera ? {camera} : {}),...(transition ? {transition} : {}),...(layerEvents.length ? {events:layerEvents} : {}),
    } satisfies Clip;
  });
  if (events.some((event) => event.target !== scene.id && !picked.has(event.target))) throw new CompileError("ANCHORED_LAYER_MISSING","El evento referencia una capa que no existe",scene.id);
  return clips;
}

export function compilePlan(value:unknown, options:Options = {}): CompiledVideoDSL {
  assertContract("creative-plan",value);
  try {
    verifyNarrative(value);
  } catch(error) {
    throw new CompileError("NARRATIVE_TRACE", error instanceof Error ? error.message : "El plan narrativo no es válido.");
  }
  const cinematic = options.cinematic ?? value.cinematic;
  if (options.cinematic && value.cinematic && contentHash(options.cinematic) !== contentHash(value.cinematic)) {
    throw new CompileError("CINEMATIC_HANDOFF", "Se recibieron dos direcciones cinematográficas distintas");
  }
  const {width=cinematic?.direction.format.width ?? 1080,height=cinematic?.direction.format.height ?? 1920,
    fps=cinematic?.direction.format.fps ?? 30,seed=14,narration,registry=snapshotBuiltins()} = options;
  if (cinematic) {
    assertContract("cinematic-plan", cinematic);
    const format = cinematic.direction.format;
    const beats = new Set(value.narrativeLayout?.storyBeats.map(({id})=>id));
    const sameIds = (left: readonly string[], right: readonly string[]) => left.length===right.length
      && new Set(left).size===left.length && left.every((id)=>right.includes(id));
    if (format.width !== width || format.height !== height || format.fps !== fps
      || !value.narrativeLayout || !sameIds(cinematic.direction.beats.map(({beatId})=>beatId),[...beats])
      || cinematic.direction.scenes.length !== value.scenes.length
      || cinematic.direction.scenes.some((scene, i)=>{
        const trace = value.scenes[i]?.narrativeTrace;
        return scene.sceneId!==value.scenes[i]?.id || !trace
          || !sameIds(scene.beatIds,trace.storyBeatIds) || !sameIds(scene.requirementIds,trace.requirementIds);
      })
      || new Set(cinematic.shots.map(({id})=>id)).size !== cinematic.shots.length
      || cinematic.assignments.length !== value.scenes.length
      || cinematic.shots.length !== cinematic.direction.scenes.reduce((total,scene)=>total+scene.shots.length,0)) {
      throw new CompileError("CINEMATIC_HANDOFF", "El plan audiovisual no corresponde a las escenas y formato fijados");
    }
  }
  assertContract("registry-snapshot",registry);
  if (narration) validateNarration(narration);
  const known = new Map(snapshotBuiltins(true).resources.map((resource) => [`${resource.resourceId}@${resource.version}`,resource.contentHash]));
  for (const resource of registry.resources) {
    if (known.get(`${resource.resourceId}@${resource.version}`) !== resource.contentHash) throw new CompileError("RESOURCE_HASH","La versión del recurso no coincide con el motor instalado", resource.resourceId);
  }

  const clips: Clip[] = [];
  const sceneIds = new Set<string>();
  const timings = new Map(narration?.alignment.segments.map((item) => [item.id,item]));
  const mixed = narration ? mixedNarrationTimeline(value.scenes,narration.alignment,fps) : undefined;
  const invalidWindow = mixed?.windows.find((window)=>window.sourceEndFrame<=window.sourceStartFrame);
  if(invalidWindow)throw new CompileError("AUDIO_SCENE_FRAMES","La voz de la escena no ocupa un intervalo válido de audio",invalidWindow.sceneId);
  const audioShifts=new Map(mixed?.windows.map((window)=>[window.sceneId,window.startFrame-window.sourceStartFrame]));
  const datasets = new Map(value.datasets?.map((set) => [set.id, set]) ?? []);
  if (datasets.size !== (value.datasets?.length ?? 0)) throw new CompileError("DATASET_DUPLICATE", "Conjunto de datos duplicado");
  let priorFrame = 0;
  let estimatedUs = 0;
  for (const scene of value.scenes) {
    if (sceneIds.has(scene.id)) throw new CompileError("DUPLICATE_SCENE","Escena duplicada",scene.id);
    sceneIds.add(scene.id);
    if (scene.datasetIds?.some((id) => !datasets.has(id))) throw new CompileError("DATASET_MISSING","La escena refiere a datos que no existen",scene.id);
    if (scene.strategy === "asset-extension") throw new CompileError("ASSET_REQUEST","El recurso necesita aprobación antes del render",scene.id);
    const selections = [...(scene.environment ? [scene.environment] : []), ...scene.layers].map((selection) => {
      try {
        return {...selection, props: datasetProps(selection.componentId, selection.props, datasets)};
      } catch (error) {
        throw new CompileError("DATASET_BINDING", error instanceof Error ? error.message : "Los datos seleccionados no son válidos", selection.id ?? scene.id);
      }
    });
    if (!cinematic && !selections.length) throw new CompileError("EMPTY_SCENE","La escena no contiene capas renderizables",scene.id);
    const startFrame = priorFrame;
    estimatedUs += Math.round(scene.targetDurationSeconds * 1_000_000);
    const fromAudio = timings.get(scene.id);
    if (narration && scene.narration?.trim() && (!fromAudio || fromAudio.endUs === null)) throw new CompileError("AUDIO_SCENE_MISSING","Falta el intervalo narrado de la escena",scene.id);
    const cutEnd = mixed?.sceneEnds.get(scene.id) ?? (fromAudio?.endUs === null || fromAudio?.endUs === undefined
      ? Math.max(startFrame+1,timeFrame(estimatedUs,fps,"nearest"))
      : Math.max(startFrame+1,timeFrame(fromAudio.endUs,fps,"ceil")));
    // Preserve the entire measured voice, including any unaligned tail, under the last visual.
    const endFrame = cinematic && narration && !mixed && scene.id === value.scenes.at(-1)?.id
      ? Math.max(cutEnd, timeFrame(narration.manifest.durationUs, fps, "ceil")) : cutEnd;
    if (cinematic) {
      const cuts = cinematicCuts(cinematic, scene, {start:startFrame,end:endFrame}, registry, narration?.alignment, audioShifts.get(scene.id) ?? 0);
      for (const cut of cuts) {
        try {
          const cutScene: Scene = {id:cut.id, narrativePurpose:scene.narrativePurpose, strategy:"composition",
            targetDurationSeconds:scene.targetDurationSeconds, layers:[], ...(cut.camera ? {camera:cut.camera} : {}),
            ...(cut.transition ? {transition:cut.transition} : {})};
          const selected = cut.selections.map((layer)=>({...layer,props:datasetProps(layer.componentId,layer.props,datasets)}));
          clips.push(...sceneClips(cutScene,selected,cut.start,cut.end,registry,cut.events,fps).map((clip,i)=>({...clip,...cut.motion[i]})));
        } catch(error) {
          throw new CinematicTimingError(cut.id, error instanceof Error ? error.message : "Composición inválida");
        }
      }
    } else {
      const events = (scene.anchors ?? []).map((anchor) => resolveAnchor(anchor,{fps,startFrame,endFrame,frameShift:audioShifts.get(anchor.segmentId) ?? 0,...(narration ? {alignment:narration.alignment} : {})}));
      clips.push(...sceneClips(scene,selections,startFrame,endFrame,registry,events,fps));
    }
    priorFrame = endFrame;
  }
  const tracks: Track[] = [{id:"visual",kind:"visual",clips}];
  if (narration) {
    if (cinematic && narration.captions) {
      const spoken = new Set(value.scenes.filter(({narration})=>narration?.trim()).map(({id})=>id));
      const measured = narration.alignment.words.filter((word)=>spoken.has(word.segmentId) && word.status==="aligned" && word.endUs!==null);
      const covered = new Map(narration.captions.cues.flatMap((cue)=>cue.wordIds.map((id)=>[id,cue] as const)));
      if ((spoken.size && !measured.length) || measured.some((word)=>{
        const cue=covered.get(word.wordId);
        return !cue || word.endUs! > cue.endUs || (word.startUs!==null && word.startUs < cue.startUs);
      })) throw new CompileError("CAPTION_COVERAGE","Los subtítulos no cubren la narración medida");
    }
    const durationInFrames = timeFrame(narration.manifest.durationUs,fps,"ceil");
    const artifact = narration.manifest.mix ?? narration.manifest.voice;
    const audioClips = mixed ? mixed.windows.map((window,index)=>({
      id:`voice-${index+1}`,startFrame:window.startFrame,sourceStartFrame:window.sourceStartFrame,sourceDurationInFrames:mixed.sourceFrames,
      durationInFrames:window.sourceEndFrame-window.sourceStartFrame,audio:{artifact},
    })) : [{id:"voice",startFrame:0,durationInFrames,audio:{artifact}}];
    tracks.push({id:"voice",kind:"audio",clips:audioClips});
    if (narration.captions) {
      const originalWords=captionWords(narration);
      const {captions,words}=mixed ? placeMixedCaptions(narration.captions,originalWords,narration.alignment,mixed.windows,fps)
        : {captions:narration.captions,words:originalWords};
      if(captions.cues.length) tracks.push({id:"captions",kind:"captions",clips:[{id:"captions",startFrame:0,durationInFrames:mixed ? priorFrame : durationInFrames,captions,props:{words}}]});
    }
    if(!mixed)priorFrame=Math.max(priorFrame,durationInFrames);
  }
  const sourceHash = contentHash({value,width,height,fps,seed,registry,narration,...(cinematic ? {cinematic} : {}),...(mixed ? {audioWindows:mixed.windows} : {})});
  const result: CompiledVideoDSL = {
    schemaVersion:version,width,height,fps,durationInFrames:priorFrame,registrySnapshot:registry,seed,tracks,
    renderManifest:{schemaVersion:version,id:`render-${sourceHash}`,compilerVersion:version,createdAt:epoch,registrySnapshotId:registry.id,sourceHash,rendererVersion,codec:"h264",audioCodec:"aac"},
  };
  validateCompiled(result);
  return result;
}

export function validateCompiled(value: unknown): asserts value is CompiledVideoDSL {
  assertContract("compiled-video-dsl",value);
  if(value.width%2 || value.height%2) throw new CompileError("DIMENSIONS","H.264 requiere dimensiones pares");
  if (value.registrySnapshot.id !== value.renderManifest.registrySnapshotId) throw new CompileError("SNAPSHOT","El manifiesto no corresponde al registro");
  const actualResources = new Map(snapshotBuiltins(true).resources.map((row) => [`${row.resourceId}@${row.version}`,row.contentHash]));
  const snapshotResources = new Map(value.registrySnapshot.resources.map((row) => [`${row.resourceId}@${row.version}`,row.contentHash]));
  if (snapshotResources.size !== value.registrySnapshot.resources.length) throw new CompileError("SNAPSHOT","El registro contiene versiones duplicadas");
  const keys = new Set<string>();
  const trackIds = new Set<string>();
  for(const track of value.tracks) {
    if (trackIds.has(track.id)) throw new CompileError("TRACK_DUPLICATE","Pista duplicada",track.id);
    trackIds.add(track.id);
    for (const clip of track.clips) {
      if(keys.has(clip.id)) throw new CompileError("CLIP_DUPLICATE","Clip duplicado",clip.id);
      keys.add(clip.id);
      if(clip.startFrame + clip.durationInFrames > value.durationInFrames || (clip.sourceDurationInFrames !== undefined && (clip.sourceStartFrame ?? 0) + clip.durationInFrames > clip.sourceDurationInFrames)) throw new CompileError("CLIP_BOUNDS","Rango del clip fuera del timeline",clip.id);
      if(track.kind==="visual" && clip.component) {
        const key = `${clip.component.componentId}@${clip.component.version}`;
        if(!snapshotResources.has(key) || actualResources.get(key) !== snapshotResources.get(key)) throw new CompileError("RESOURCE_HASH","El clip usa una versión de recurso incompatible",clip.id);
        validateProps(clip.component,clip.props ?? {});
      } else if ((track.kind==="audio" && !clip.audio) || (track.kind==="captions" && !clip.captions) || track.kind==="visual") {
        throw new CompileError("CLIP_CONTENT","Clip incompatible con su pista",clip.id);
      }
      if(clip.events?.some((event)=>event.frame<clip.startFrame || event.frame>=clip.startFrame+clip.durationInFrames || !supportedEvents.has(event.event))) throw new CompileError("EVENT_BOUNDS","Evento de clip inválido",clip.id);
      if(clip.keyframes?.some((keyframe)=>keyframe.frame >= clip.durationInFrames || !["x","y","scale","rotationDeg","opacity"].includes(keyframe.property) || typeof keyframe.value !== "number")) throw new CompileError("KEYFRAME","Fotograma clave o propiedad inválido",clip.id);
    }
  }
}
