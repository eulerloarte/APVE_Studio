import type {ReactNode} from "react";
import {enter, palette, type VisualContext} from "@apve/motion";

const font = 'Arial, Helvetica, sans-serif';
const mono = '"Consolas", "Liberation Mono", monospace';

function Surface({header, children, context}: {header: string; children: ReactNode; context: VisualContext}) {
  return <div style={{margin: "0 7.2%", fontFamily: font, background: palette.panel, border: `1px solid ${palette.border}`, borderRadius: 24, color: palette.white, opacity: enter(context.frame), overflow: "hidden"}}>
    <div style={{height: 72, display: "flex", alignItems: "center", gap: 13, padding: "0 25px", borderBottom: `1px solid ${palette.border}`, fontSize: 24, color: palette.muted}}>
      {[palette.warm, palette.accent, palette.blue].map((color) => <span key={color} style={{width: 10, height: 10, background: color, borderRadius: 10}}/>)}
      <span style={{marginLeft: "auto"}}>{header}</span>
    </div>
    {children}
  </div>;
}

export function Terminal({title, lines, context}: {title: string; lines: string[]; context: VisualContext}) {
  const visible = Math.floor(context.frame * 1.7);
  let offset = 0;
  return <Surface header={title} context={context}>
    <div style={{padding: "40px 32px 48px", fontFamily: mono, fontSize: 28, minHeight: 310, whiteSpace: "pre-wrap", overflowWrap: "anywhere"}}>
      {lines.map((line, i) => {
        const characters = Math.max(0, visible - offset);
        offset += line.length + 9;
        return <div key={i} style={{color: i % 3 === 0 ? palette.accent : palette.white, minHeight: 43}}>{line.slice(0, characters)}</div>;
      })}
      <span style={{display: "inline-block", width: 14, height: 27, background: palette.accent, opacity: Math.floor(context.frame / 12) % 2 === 0 ? 1 : .12}}/>
    </div>
  </Surface>;
}

export function Interface({title, items, variant, context}: {title: string; items: {label: string; detail?: string}[]; variant: string; context: VisualContext}) {
  return <Surface header={title} context={context}>
    <div style={{padding: "31px 34px", display: "grid", gap: 16, gridTemplateColumns: variant === "dashboard" || variant === "comparison-card" ? "repeat(2, minmax(0, 1fr))" : "minmax(0, 1fr)"}}>
      {items.map((item, i) => <div key={i} style={{padding: "21px 22px", minHeight: 46, background: "#132c35", borderLeft: `3px solid ${i % 2 ? palette.blue : palette.accent}`, transform: `translateX(${24 * (1 - enter(context.frame, 20, i * 5))}px)`, opacity: enter(context.frame, 20, i * 5), fontSize: 32, overflowWrap: "anywhere", marginLeft: variant === "chat-interface" && i % 2 ? 90 : 0}}>
        {variant === "flow-diagram" || variant === "timeline" ? <span style={{color: palette.accent, marginRight: 22}}>{String(i + 1).padStart(2, "0")}</span> : null}
        <span>{item.label}</span>{item.detail && <div style={{color: palette.muted, fontSize: 23, marginTop: 8}}>{item.detail}</div>}
      </div>)}
    </div>
  </Surface>;
}
