import "@fontsource-variable/inter";
import "@fontsource-variable/newsreader";
import {AbsoluteFill, Audio, Easing, Sequence, interpolate, useCurrentFrame} from "remotion";
import {Visual, getDefinition, type Props} from "@apve/component-registry";
import type {CompiledVideoDSL} from "@apve/contracts";
import {enter,palette} from "@apve/motion";

type Track = CompiledVideoDSL["tracks"][number];
type Clip = Track["clips"][number];
export type CompositionProps = {dsl:CompiledVideoDSL;audioSources?:Record<string,string>};

const placement = {heading:192,main:655,secondary:1355,corner:91,footer:1660,background:400} as const;
const typography = '"Inter Variable", Arial, sans-serif';
const nominalEasing = {linear:Easing.linear,"ease-in":Easing.in(Easing.quad),"ease-out":Easing.out(Easing.quad),"ease-in-out":Easing.inOut(Easing.quad)};

function frameProperty(clip:Clip, name:string, localFrame:number, defaultValue:number) {
  const frames = clip.keyframes?.filter((key) => key.property === name).sort((a,b)=>a.frame-b.frame);
  if (!frames?.length) return defaultValue;
  const values = frames.map((key) => typeof key.value === "number" ? key.value : defaultValue);
  if (frames.length === 1) return values[0] ?? defaultValue;
  if (frames.some((key)=>key.easing)) {
    const next=frames.findIndex((key)=>key.frame>=localFrame);
    if (next<1) return next===0 ? values[0]! : values.at(-1)!;
    return interpolate(localFrame,[frames[next-1]!.frame,frames[next]!.frame],[values[next-1]!,values[next]!],
      {easing:nominalEasing[frames[next]!.easing ?? "linear"]});
  }
  return interpolate(localFrame,frames.map((key)=>key.frame),values,{extrapolateLeft:"clamp",extrapolateRight:"clamp"});
}

function Layer({clip,dsl}: {clip:Clip;dsl:CompiledVideoDSL}) {
  const localFrame = useCurrentFrame();
  if (!clip.component) return null;
  const def = getDefinition(clip.component);
  const absoluteFrame = localFrame + clip.startFrame;
  const reveal = clip.events?.find((event) => event.event === "show");
  if(reveal && reveal.frame > absoluteFrame) return null;
  const events = clip.events?.filter((event)=>event.frame<=absoluteFrame) ?? [];
  const action = events.findLast((event)=>event.event==="action");
  const camera = events.findLast((event)=>event.event==="camera");
  const emphasis = events.findLast((event)=>event.event==="emphasize");
  const count = events.findLast((event)=>event.event==="count");
  const countAt = clip.events?.find((event)=>event.event==="count")?.frame;
  const nextTransition = events.findLast((event)=>event.event==="transition");
  const transitionKind = nextTransition?.parameters?.kind ?? clip.transition?.kind;
  const transitionStart = nextTransition ? nextTransition.frame-clip.startFrame : 0;
  const transitionLength = nextTransition
    ? Number(nextTransition.parameters?.durationInFrames ?? 16)
    : (clip.transition?.durationInFrames ?? 0);
  const progress = transitionLength > 0 ? enter(localFrame, transitionLength,transitionStart) : 1;
  const props: Props = action?.parameters?.action && def.family==="character" ? {...clip.props, action:action.parameters.action} : clip.props ?? {};
  const activeCamera = camera?.parameters?.preset ?? clip.camera?.preset;
  const animationFrame = def.family==="kpi" && countAt !== undefined
    ? Math.max(0,absoluteFrame-(count?.frame ?? countAt))
    : reveal ? absoluteFrame-reveal.frame : localFrame+(clip.sourceStartFrame ?? 0);
  const x = frameProperty(clip,"x",localFrame,clip.transform?.x ?? 0) + (transitionKind==="slide" ? 62*(1-progress) : 0);
  const y = frameProperty(clip,"y",localFrame,clip.transform?.y ?? 0);
  const size = frameProperty(clip,"scale",localFrame,clip.transform?.scale ?? 1);
  const rotation = frameProperty(clip,"rotationDeg",localFrame,clip.transform?.rotationDeg ?? 0);
  const opacity = frameProperty(clip,"opacity",localFrame,clip.transform?.opacity ?? 1) * (transitionKind==="fade" ? progress : 1);
  const glow = emphasis ? Math.max(0,1-(absoluteFrame-emphasis.frame)/22) : 0;
  return <div style={{
    position:"absolute",top:placement[def.placement],width:"100%",zIndex:clip.layer ?? 0,opacity,
    transform:`translate(${x}px,${y}px) rotate(${rotation}deg) scale(${size})`,
    clipPath:transitionKind==="wipe" ? `inset(0 ${100*(1-progress)}% 0 0)` : undefined,
    filter:glow ? `drop-shadow(0 0 ${glow*24}px ${palette.accent})` : undefined,
  }}>
    <Visual reference={clip.component} input={props} context={{
      frame:animationFrame,fps:dsl.fps,duration:clip.durationInFrames,width:1080,height:1920,seed:dsl.seed,
      ...(typeof activeCamera==="string" ? {camera:activeCamera} : {}),
    }}/>
  </div>;
}

function Captions({clip,fps}: {clip:Clip;fps:number}) {
  const frame = useCurrentFrame() + clip.startFrame;
  const cue = clip.captions?.cues.find((item)=>frame>=Math.floor(item.startUs*fps/1_000_000) && frame<Math.ceil(item.endUs*fps/1_000_000));
  if(!cue || !clip.captions) return null;
  const rawWords = clip.props?.words;
  const words = Array.isArray(rawWords) ? rawWords as {id:string;text:string;startUs:number;endUs:number}[] : [];
  const rendered = cue.wordIds.map((id)=>words.find((word)=>word.id===id));
  const canHighlight = rendered.every((word)=>word !== undefined) && rendered.map((word)=>word?.text).join(" ")===cue.text;
  return <div style={{position:"absolute",bottom:144,left:80,right:80,zIndex:110,textAlign:"center",font:`700 44px/1.24 ${typography}`}}>
    <span style={{boxDecorationBreak:"clone",padding:"7px 15px",borderRadius:12,background:"rgba(8,18,32,.88)",color:palette.white}}>
      {canHighlight ? rendered.map((word,index)=> {
        if(!word) return null;
        const active = frame >= Math.floor(word.startUs*fps/1_000_000) && frame < Math.ceil(word.endUs*fps/1_000_000);
        return <span key={word.id} style={{color:active ? palette.accent : palette.white}}>{index ? " " : ""}{word.text}</span>;
      }) : cue.text}
    </span>
  </div>;
}

export function GeneratorComposition({dsl,audioSources={}}:CompositionProps) {
  const frame = useCurrentFrame();
  const layers = dsl.tracks.flatMap((track)=>track.clips.map((clip)=>({kind:track.kind,clip}))).sort((a,b)=>(a.clip.layer ?? 0)-(b.clip.layer ?? 0));
  const visibleVisuals = layers.filter(({kind,clip})=>kind==="visual" && frame>=clip.startFrame && frame<clip.startFrame+clip.durationInFrames);
  const sceneStarts = [...new Set(layers.filter(({kind})=>kind==="visual").map(({clip})=>clip.startFrame))].sort((a,b)=>a-b);
  const ordinal = visibleVisuals.length ? sceneStarts.indexOf(visibleVisuals[0]?.clip.startFrame ?? -1)+1 : sceneStarts.length;
  const accent = ordinal % 2 ? palette.accent : palette.warm;
  return <AbsoluteFill style={{background:`radial-gradient(ellipse at 90% 72%,${ordinal%2 ? "#152b39" : "#2b272f"},${palette.ink} 65%)`,overflow:"hidden",color:palette.white}}>
    <div style={{position:"absolute",width:1080,height:1920,left:0,top:0,transformOrigin:"top left",transform:`scale(${dsl.width/1080},${dsl.height/1920})`}}>
      <div style={{position:"absolute",inset:0,opacity:.36,backgroundSize:"80px 80px",backgroundImage:"linear-gradient(#183743 1px,transparent 1px),linear-gradient(90deg,#183743 1px,transparent 1px)"}}/>
      <div style={{position:"absolute",top:96,left:78,right:78,borderBottom:`1px solid ${palette.border}`,paddingBottom:24,font:`650 19px ${typography}`,letterSpacing:".15em",display:"flex",justifyContent:"space-between",color:palette.muted}}>
        <span style={{color:accent}}>APVE / GENERATOR</span><span>{String(ordinal).padStart(2,"0")} / {String(sceneStarts.length).padStart(2,"0")}</span>
      </div>
      {layers.map(({kind,clip})=>{
        const source = clip.audio ? audioSources[clip.audio.artifact.id] : undefined;
        return <Sequence key={clip.id} from={clip.startFrame} durationInFrames={clip.durationInFrames} layout="none">
          {kind==="visual" ? <Layer clip={clip} dsl={dsl}/> : null}
          {kind==="captions" ? <Captions clip={clip} fps={dsl.fps}/> : null}
          {kind==="audio" && source && clip.audio ? <Audio src={source} volume={Math.min(4,10**((clip.audio.gainDb ?? 0)/20))} trimBefore={clip.sourceStartFrame ?? 0}/> : null}
        </Sequence>;
      })}
      <div style={{position:"absolute",bottom:75,left:78,right:78,height:3,background:palette.border}}>
        <div style={{width:`${100*(frame+1)/dsl.durationInFrames}%`,height:"100%",background:accent}}/>
      </div>
    </div>
  </AbsoluteFill>;
}
