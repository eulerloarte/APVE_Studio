import {scaleLinear} from "d3-scale";
import {arc, line, pie} from "d3-shape";
import {enter, palette, type VisualContext} from "@apve/motion";

export type Datum = {label: string; value: number; x?: number};
export type Series = {title: string; unit: string; source: string; period?: string; synthetic?: boolean; data: Datum[]};
const colors = [palette.accent, palette.blue, palette.warm, "#e7a9ff", "#fff7e7"];
const font = "Arial, Helvetica, sans-serif";
const px = 840;
const py = 540;

export function KPIWidget({label, value, unit, source, synthetic, context}: {
  label: string; value: number; unit: string; source?: string; synthetic?: boolean; context: VisualContext;
}) {
  const display = new Intl.NumberFormat("es-PE", {maximumFractionDigits: 2}).format(value * enter(context.frame, 32));
  return <section style={{margin: "0 7.2%", padding: "38px 43px", border: `1px solid ${palette.border}`, borderTop: `3px solid ${palette.accent}`, background: palette.panel, fontFamily: font}}>
    <div style={{color: palette.muted, fontSize: 29}}>{label}</div>
    <div style={{fontSize: 125, fontWeight: 700, lineHeight: 1.18, letterSpacing: "-.07em", color: palette.accent}}>
      {display}<span style={{fontSize: 54, letterSpacing: "-.025em", marginLeft: 12}}>{unit}</span>
    </div>
    {(source || synthetic) && <div style={{fontSize: 21, color: palette.muted}}>{[source, synthetic ? "Datos sintéticos" : ""].filter(Boolean).join(" · ")}</div>}
  </section>;
}

export function Chart({series, variant, context}: {series: Series; variant: string; context: VisualContext}) {
  const progress = enter(context.frame, 34);
  const points = variant === "ranking" ? [...series.data].sort((a,b) => b.value-a.value) : series.data;
  const y = scaleLinear().domain([Math.min(0,...points.map((v) => v.value)), Math.max(1,...points.map((v) => v.value))]).nice().range([450, 38]);
  const x = scaleLinear().domain([0, Math.max(1, points.length - 1)]).range([85, 797]);
  const xNumbers = points.map((v, i) => v.x ?? i);
  const scatterX = scaleLinear().domain([Math.min(...xNumbers), Math.max(...xNumbers) + (new Set(xNumbers).size === 1 ? 1 : 0)]).nice().range([85, 797]);
  const zero = y(0);
  const yValue = (v: Datum) => y(v.value * progress);
  const path = line<Datum>().x((_, i) => x(i)).y(yValue)(points) ?? "";
  const cellWidth = 712 / points.length;
  const isGrid = variant === "heatmap" || variant === "geographic-map" || variant === "pictogram-grid" || variant === "proportional-object-grid";
  const isLine = variant === "line-chart" || variant === "area-chart" || variant === "scatter-plot";
  const donut = variant === "donut-chart";
  const hasAxis = !isGrid && !donut;
  const wedges = pie<Datum>().sort(null).value((v) => v.value)(points);
  const wedge = arc<(typeof wedges)[number]>().innerRadius(87).outerRadius(177);
  return <section style={{margin: "0 7.2%", padding: "34px 30px 28px", background: palette.panel, border: `1px solid ${palette.border}`, borderRadius: 24, fontFamily: font, color: palette.white}}>
    <div style={{display: "flex", justifyContent: "space-between", gap: 20, alignItems: "baseline"}}>
      <strong style={{fontSize: 32}}>{series.title}</strong><span style={{fontSize: 21, color: palette.accent}}>{series.unit}</span>
    </div>
    <svg role="img" aria-label={series.title} width="100%" viewBox={`0 0 ${px} ${py}`} style={{marginTop: 16, display: "block"}}>
      {hasAxis && y.ticks(5).map((tick) => <g key={tick}>
        <path d={`M77 ${y(tick)}H816`} stroke={tick === 0 ? palette.muted : palette.border} />
        <text x="67" y={y(tick)+7} textAnchor="end" fill={palette.muted} fontSize="23">{tick}</text>
      </g>)}
      {donut && <g transform="translate(280,245)" opacity={progress}>{wedges.map((part, i) => <path key={i} fill={colors[i%colors.length]} d={wedge(part) ?? ""}/>)}</g>}
      {donut && points.map((p,i) => <text key={i} x="501" y={84+i*42} fill={colors[i%colors.length]} fontSize="24">{p.label} · {p.value}</text>)}
      {isGrid && points.map((p, i) => {
        const tx = 134 + (i % 4) * 188;
        const ty = 115 + Math.floor(i / 4) * 156;
        const ratio = Math.abs(p.value) / Math.max(1, ...points.map((v) => Math.abs(v.value)));
        return <g key={i} transform={`translate(${tx},${ty})`}>
          <rect x="-68" y="-49" width="136" height="98" rx="11" fill={colors[i%colors.length]} opacity={Math.max(.15, ratio*progress)}/>
          <text textAnchor="middle" fontSize="25" y="8" fill={palette.ink} fontWeight="700">{p.value}</text>
          <text textAnchor="middle" fontSize="22" y="79" fill={palette.white}>{p.label}</text>
        </g>;
      })}
      {isLine && variant !== "scatter-plot" && points.length > 1 && <>
        {variant === "area-chart" && <path d={`${path}L${x(points.length-1)} ${zero}L${x(0)} ${zero}Z`} fill={palette.accent} opacity=".23"/>}
        <path d={path} stroke={palette.accent} strokeWidth="5" fill="none"/>
      </>}
      {hasAxis && points.map((p,i) => {
        const tx = isLine ? (variant === "scatter-plot" ? scatterX(xNumbers[i] ?? i) : x(i)) : 85 + (i + .5) * cellWidth;
        return <g key={i}>
          {isLine ? <circle cx={tx} cy={yValue(p)} r="8" fill={palette.warm}/> : <rect x={tx-cellWidth*.33} y={Math.min(yValue(p),zero)} width={cellWidth*.66} height={Math.abs(zero-yValue(p))} rx="5" fill={colors[i%colors.length]}/>}
          <text x={tx} y={p.value >= 0 ? yValue(p)-15 : yValue(p)+28} textAnchor="middle" fontSize="24" fill={palette.white}>{p.value}</text>
          <text x={tx} y="500" textAnchor="middle" fontSize="20" fill={palette.muted}>{p.label}</text>
        </g>;
      })}
    </svg>
    <div style={{fontSize: 21, color: palette.muted, lineHeight: 1.4}}>{[series.source, series.period, series.synthetic ? "Datos sintéticos" : ""].filter(Boolean).join(" · ")}</div>
  </section>;
}
