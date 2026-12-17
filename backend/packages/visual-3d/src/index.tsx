import {ThreeCanvas} from "@remotion/three";
import {useThree} from "@react-three/fiber";
import {useLayoutEffect} from "react";
import {enter, palette, seeded, type VisualContext} from "@apve/motion";

type WorldProps = {variant: string; seed?: number; lighting?: "day" | "dusk" | "night"; values?: number[]; context: VisualContext};
type Position = [number, number, number];

function Camera({context}: {context: VisualContext}) {
  const camera = useThree((state) => state.camera);
  const elapsed = context.frame / context.fps;
  useLayoutEffect(() => {
    const angle = (context.camera === "camera.pan" ? .85 : .52) + elapsed * .075;
    const distance = context.camera === "camera.dolly-forward" ? Math.max(11, 22 - elapsed * .62) : 18;
    camera.position.set(Math.cos(angle) * distance, 11, Math.sin(angle) * distance);
    camera.lookAt(0, 2.3, 0);
    camera.updateMatrixWorld();
  }, [camera, context.camera, elapsed]);
  return null;
}

function Block({position, size, color}: {position: Position; size: Position; color: string}) {
  return <mesh position={position}><boxGeometry args={size}/><meshStandardMaterial color={color} roughness={.82}/></mesh>;
}

function Vehicle({position, color}: {position: Position; color: string}) {
  return <group position={position}>
    <Block position={[0,.25,0]} size={[.57,.37,1.21]} color={color}/>
    <Block position={[0,.5,.05]} size={[.45,.23,.52]} color="#547b8b"/>
    {[-.49,.49].flatMap((z) => [-.28,.28].map((x) => <Block key={`${x}-${z}`} position={[x,.15,z]} size={[.13,.27,.24]} color="#061c2a"/>))}
  </group>;
}

function People({context}: {context: VisualContext}) {
  const stride = Math.sin(context.frame / 5) * .29;
  return <group position={[.8,0,-.7]}>
    <Block position={[0,.8,0]} size={[.46,.54,.28]} color={palette.accent}/>
    <mesh position={[0,1.21,0]}><icosahedronGeometry args={[.2,0]}/><meshStandardMaterial color="#e4a58d"/></mesh>
    <Block position={[-.13,.29,stride]} size={[.13,.52,.15]} color="#476188"/>
    <Block position={[.13,.29,-stride]} size={[.13,.52,.15]} color="#476188"/>
  </group>;
}

function City({seed, context}: {seed: number; context: VisualContext}) {
  const buildings = Array.from({length: 25}, (_, i) => {
    const height = .55 + seeded(seed, i) * 4.4;
    const x = (i % 5 - 2) * 2.15;
    const z = (Math.floor(i / 5) - 2) * 2.15;
    const color = ["#5b89aa", "#64978f", "#e7a87f", "#323d69"][Math.floor(seeded(seed + 12, i)*4)] ?? "#5b89aa";
    return <group key={i} position={[x,0,z]}>
      <Block position={[0,height/2,0]} size={[1.25,height,1.25]} color={color}/>
      <Block position={[0,height+.1,0]} size={[.57,.2,.57]} color="#99c7c1"/>
      <Block position={[0,height*.49,.632]} size={[.72,height*.66,.025]} color="#203849"/>
    </group>;
  });
  return <>
    <Block position={[0,-.15,0]} size={[12,.3,12]} color="#2a5362"/>
    {buildings}
    <Vehicle position={[1.05,0,(context.frame / context.fps * .82)%12-6]} color={palette.warm}/>
    <Vehicle position={[-3.25,0,6-(context.frame / context.fps * .54)%12]} color={palette.accent}/>
    <People context={context}/>
  </>;
}

function Interior({variant, context}: {variant: string; context: VisualContext}) {
  const office = variant === "office" || variant === "bedroom";
  return <>
    <Block position={[0,-.17,0]} size={[10,.34,10]} color="#487377"/>
    <Block position={[-4.9,2,0]} size={[.2,4,10]} color="#58768c"/>
    <Block position={[0,2,-4.9]} size={[10,4,.2]} color="#39556d"/>
    <Block position={[0,2.7,-4.75]} size={[5,1.7,.13]} color="#8fbbd0"/>
    {(office ? [-2,2] : [-3.2,0,3.2]).map((x,i) => <group key={x} position={[x,0,-1.5]}>
      <Block position={[0,.9,0]} size={[1.9,.22,1.3]} color={i%2 ? "#ffbb75" : "#819b8f"}/>
      <Block position={[-.65,.42,0]} size={[.17,.86,.9]} color="#234350"/>
      <Block position={[.65,.42,0]} size={[.17,.86,.9]} color="#234350"/>
      <Block position={[0,1.41,-.35]} size={[1.17,.68,.17]} color={office ? "#173441" : "#516278"}/>
      <Block position={[0,1.41,-.25]} size={[1.02,.51,.028]} color="#82d5c8"/>
    </group>)}
    <People context={context}/>
  </>;
}

export function World({variant, seed, lighting = "dusk", values, context}: WorldProps) {
  const intensity = lighting === "night" ? 1.2 : lighting === "day" ? 3.7 : 2.7;
  const height = Math.min(700, Math.round(context.height * .39));
  const width = Math.round(context.width * .86);
  const isBars = variant === "bar-chart-3d" || variant === "data-driven-building";
  const isRoom = ["office", "bedroom", "factory", "warehouse", "data-center", "computer", "mobile-device", "industrial-equipment"].includes(variant);
  return <div style={{margin: "0 auto", width, height, overflow: "hidden", borderRadius: 22, border: `1px solid ${palette.border}`, opacity: enter(context.frame, 19)}}>
    <ThreeCanvas width={width} height={height} camera={{fov: 37, near: .1, far: 65}} gl={{antialias: false}}>
      <color attach="background" args={[lighting === "night" ? "#142733" : "#1b3a49"]}/>
      <ambientLight intensity={.9}/>
      <directionalLight position={[5,9,6]} intensity={intensity} color={lighting === "dusk" ? "#ffceab" : "#e2f4ff"}/>
      <Camera context={context}/>
      {isBars && <>
        <Block position={[0,-.19,0]} size={[12,.34,10]} color="#355969"/>
        {(values ?? [2,4,6]).map((value,i) => {
          const bar = Math.max(.025,value / Math.max(1,...(values ?? [2,4,6])) * 5 * enter(context.frame, 28));
          return <Block key={i} position={[(i - ((values?.length ?? 3)-1)/2) * 1.8,bar/2,0]} size={[1.2,bar,1.2]} color={[palette.accent,palette.blue,palette.warm][i%3] ?? palette.accent}/>;
        })}
      </>}
      {isRoom && <Interior variant={variant} context={context}/>}
      {variant === "vehicle" && <Vehicle position={[0,1.5,0]} color={palette.warm}/>}
      {variant === "presenter" && <People context={context}/>}
      {!isBars && !isRoom && !["vehicle","presenter"].includes(variant) && <City seed={seed ?? context.seed} context={context}/>}
    </ThreeCanvas>
  </div>;
}
