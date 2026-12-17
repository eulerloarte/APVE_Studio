import type {CSSProperties} from "react";
import {enter, palette, type VisualContext} from "@apve/motion";

const serif = '"Newsreader Variable", Georgia, serif';
const sans = '"Inter Variable", Arial, sans-serif';

export function AnimatedTitle({text, kicker, subtitle, align = "left", context}: {
  text: string; kicker?: string; subtitle?: string; align?: "left" | "center"; context: VisualContext;
}) {
  const appearance = enter(context.frame, 23);
  return <div style={{
    width: "100%", boxSizing: "border-box", textAlign: align, padding: "6.7% 7.2% 0",
    transform: `translateY(${26 * (1 - appearance)}px)`, opacity: appearance,
  }}>
    {kicker && <div style={{font: `700 23px ${sans}`, letterSpacing: ".23em", color: palette.accent, marginBottom: 32}}>{kicker}</div>}
    <div style={{fontFamily: serif, fontSize: text.length > 58 ? 83 : text.length > 35 ? 101 : 123, lineHeight: .99, letterSpacing: "-.049em", color: palette.white, whiteSpace: "pre-line", overflowWrap: "anywhere"}}>{text}</div>
    {subtitle && <div style={{font: `400 32px/1.36 ${sans}`, marginTop: 28, maxWidth: "90%", marginInline: align === "center" ? "auto" : undefined, color: palette.muted}}>{subtitle}</div>}
  </div>;
}

export function Label({text, variant, context}: {
  text: string; variant: "highlight" | "numeric" | "chapter" | "progress" | "cta"; context: VisualContext;
}) {
  const common: CSSProperties = {margin: "0 7.2%", color: palette.white, fontFamily: sans, opacity: enter(context.frame, 16), fontSize: 32};
  if (variant === "progress") {
    const width = Math.min(100, context.frame / Math.max(1, context.duration - 1) * 100);
    return <div style={common}><div style={{marginBottom: 16}}>{text}</div><div style={{height: 9, background: palette.border}}><div style={{width: `${width}%`, height: "100%", background: palette.accent}} /></div></div>;
  }
  const prominent = variant === "numeric" || variant === "highlight";
  return <div style={{...common, fontSize: prominent ? 72 : 32, color: prominent ? palette.warm : palette.accent, letterSpacing: variant === "chapter" ? ".2em" : undefined}}>
    {variant === "cta" ? <span style={{border: `1px solid ${palette.accent}`, padding: "18px 25px", display: "inline-block"}}>{text} →</span> : text}
  </div>;
}
