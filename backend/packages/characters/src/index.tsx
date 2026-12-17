import {palette, type VisualContext} from "@apve/motion";

const pixel = ["000111111000", "001111111100", "001222222100", "002222222200", "002323232200", "002222222200", "000222222000", "000044440000", "000444444000", "002444444200", "002444444200", "000055550000", "000550055000", "005550055500"];
const inks = ["transparent", "#292939", "#faac83", "#412937", palette.accent, palette.blue];

export function Character({name, variant, action, context}: {name: string; variant: "pixel" | "vector"; action: string; context: VisualContext}) {
  const walking = action === "Walk";
  const offset = walking ? Math.sin(context.frame / 6) * 8 : Math.sin(context.frame / 15) * 3;
  const waving = action === "Celebrate" || action === "Point";
  return <div style={{display: "grid", justifyItems: "center", gap: 14, font: "700 25px Arial", color: palette.white, transform: `translateY(${offset}px)`}}>
    {variant === "pixel"
      ? <svg width="200" height="234" viewBox="0 0 12 14" shapeRendering="crispEdges" aria-label={name}>{pixel.flatMap((row, y) => [...row].map((cell, x) => cell === "0" ? null : <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={inks[Number(cell)]}/>))}</svg>
      : <svg width="200" height="234" viewBox="0 0 200 234" aria-label={name}>
        <path d="M40 219v-26a60 60 0 01120 0v26z" fill={palette.accent}/>
        <path d={waving ? "M135 166l40-43 11-28" : "M135 166l29 37"} fill="none" stroke={palette.accent} strokeWidth="15" strokeLinecap="round"/>
        <circle cx="100" cy="87" r="52" fill="#faac83"/><path d="M50 82a53 53 0 01100 0c-24-1-40-11-48-28-19 18-32 23-52 28z" fill="#292939"/>
        <circle cx="81" cy="92" r="4" fill="#412937"/><circle cx="119" cy="92" r="4" fill="#412937"/>
        <ellipse cx="100" cy="112" rx={action === "Speak" ? 9 : 6} ry={action === "Speak" ? 2 + Math.abs(Math.sin(context.frame / 3)) * 6 : 2} fill="#412937"/>
      </svg>}
    <span>{name}</span>
  </div>;
}
