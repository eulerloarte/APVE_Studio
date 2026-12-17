import {AnimatedTitle, Label} from "@apve/typography";
import {Interface, Terminal} from "@apve/visual-2d";
import {Notification as NotificationBanner} from "@apve/visual-2d/notification";
import {Character} from "@apve/characters";
import {Chart, KPIWidget, type Series} from "@apve/data-visualization";
import {World} from "@apve/visual-3d";
import {palette, type VisualContext} from "@apve/motion";
import {getDefinition, type Props, type ResourceReference} from "./catalog.js";

export {getDefinition, listDefinitions, validateProps, version} from "./catalog.js";
export type {Props, ResourceReference} from "./catalog.js";

export function Visual({reference, input, context}: {reference: ResourceReference; input: Props; context: VisualContext}) {
  const definition = getDefinition(reference);
  const {variant} = definition;
  if (definition.family === "title") {
    const {text, kicker, subtitle, align} = input as {text:string;kicker?:string;subtitle?:string;align?:"left"|"center"};
    return <AnimatedTitle {...{text, ...(kicker ? {kicker} : {}), ...(subtitle ? {subtitle} : {}), ...(align ? {align} : {}), context}}/>;
  }
  if (definition.family === "label") {
    const labels = {"highlighted-text":"highlight", "numeric-label":"numeric", "chapter-indicator":"chapter", "progress-bar":"progress", "call-to-action":"cta"} as const;
    return <Label text={input.text as string} variant={labels[variant as keyof typeof labels]} context={context}/>;
  }
  if (definition.family === "terminal") return <Terminal title={input.title as string} lines={input.lines as string[]} context={context}/>;
  if (definition.family === "interface") return <Interface title={input.title as string} items={input.items as {label:string;detail?:string}[]} variant={variant} context={context}/>;
  if (definition.family === "notification") {
    const {title,message,level}=input as {title:string;message:string;level?:"info"|"success"|"warning"};
    return <NotificationBanner title={title} message={message} {...(level ? {level} : {})} context={context}/>;
  }
  if (definition.family === "character") return <Character name={input.name as string} variant={variant as "pixel"|"vector"} action={(input.action as string|undefined) ?? "Idle"} context={context}/>;
  if (definition.family === "kpi") return <KPIWidget {...input as {label:string;value:number;unit:string;source?:string;synthetic?:boolean}} context={context}/>;
  if (definition.family === "chart") return <Chart series={input as Series} variant={variant} context={context}/>;
  if (definition.family === "world") {
    const {seed,lighting,values,labels,unit,source,synthetic} = input as {seed?:number;lighting?:"day"|"dusk"|"night";values?:number[];labels?:string[];unit?:string;source?:string;synthetic?:boolean};
    return <>
      <World {...{variant,context,...(seed === undefined ? {} : {seed}),...(lighting ? {lighting} : {}),...(values ? {values} : {})}}/>
      {source && <div style={{margin: "18px 7.2%", font: "22px Arial", color: palette.muted}}>
        {labels?.map((label,i) => `${label} ${values?.[i] ?? ""}${unit ? ` ${unit}` : ""}`).join(" · ")}
        <div>{[source,synthetic ? "Datos sintéticos" : ""].filter(Boolean).join(" · ")}</div>
      </div>}
    </>;
  }
  return <div style={{margin: "0 8%", textAlign: "center", font: "700 44px/1.25 Arial", color: palette.white, background: "rgba(8,18,32,.86)", borderRadius: 14, padding: "15px 20px"}}>{input.text as string}</div>;
}
