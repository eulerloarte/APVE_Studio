import Ajv from "ajv";
import type {JsonValue} from "@apve/contracts";

export type Props = Record<string, JsonValue>;
type Schema = Record<string, unknown>;
type Placement = "heading" | "main" | "secondary" | "corner" | "footer" | "background";
type Family = "title" | "label" | "terminal" | "interface" | "character" | "chart" | "kpi" | "world" | "caption" | "notification";
export type Definition = {family: Family; variant: string; label: string; placement: Placement; schema: Schema; actions: readonly string[]; version: string; review?: true};
export const version = "1.0.0" as const;

const text = (maxLength: number) => ({type: "string", minLength: 1, maxLength});
const num = (minimum: number, maximum: number) => ({type: "number", minimum, maximum});
const enumeration = (...items: string[]) => ({type: "string", enum: items});
const list = (items: Schema, maxItems = 8) => ({type: "array", items, minItems: 1, maxItems});
const object = (properties: Record<string, Schema>, required: string[] = []) => ({type: "object", additionalProperties: false, properties, required});

const datum = object({label: text(20), value: num(-1e9,1e9), x: num(-1e9,1e9)}, ["label","value"]);
const graph = object({title: text(70), unit: text(30), source: text(115), period: text(48), synthetic: {type: "boolean"}, data: list(datum, 8)}, ["title","unit","source","data"]);
const kpi = object({label: text(60), value: num(-1e9,1e9), unit: text(20), source: text(115), synthetic: {type: "boolean"}}, ["label","value","unit","source"]);
const actorActions = ["Idle", "Walk", "Sit", "Point", "Speak", "Sleep", "WakeUp", "UseLaptop", "UsePhone", "Celebrate"];
const world = object({seed: {type: "integer", minimum: 0, maximum: 4294967295}, lighting: enumeration("day","dusk","night"), values: list(num(0,1e9), 7), labels: list(text(20),7), unit: text(20), source: text(115), synthetic: {type:"boolean"}});
const panel = object({title: text(50), items: list(object({label: text(70),detail: text(115)}, ["label"]), 5)}, ["title","items"]);
const label = object({text: text(100)}, ["text"]);
const terminal = object({title: text(50), lines: list(text(96), 7)}, ["title","lines"]);
const title = object({text: text(118), kicker: text(42), subtitle: text(165), align: enumeration("left","center")}, ["text"]);

const catalog = new Map<string, Definition>();
function add(id: string, family: Family, variant: string, label: string, placement: Placement, schema: Schema, actions: readonly string[] = []) {
  catalog.set(id, {family, variant, label, placement, schema, actions,version});
}

add("typography.animated-title","title","animated-title","Título animado","heading",title);
for (const [id, name, place] of [
  ["highlighted-text","Texto destacado","secondary"],["numeric-label","Etiqueta numérica","secondary"],
  ["chapter-indicator","Capítulo","corner"],["progress-bar","Progreso","footer"],["call-to-action","Llamada a la acción","footer"],
] as const) add(`typography.${id}`,"label",id,name,place,label);
add("typography.caption-track","caption","caption-track","Subtítulo","footer",label);
add("interface.terminal","terminal","terminal","Terminal","main",terminal);
add("interface.code-editor","terminal","code-editor","Editor de código","main",terminal);
for (const [id,name] of [
  ["browser-window","Navegador"],["chat-interface","Conversación"],["mobile-mockup","Interfaz móvil"],["dashboard","Panel"],
  ["information-card","Tarjeta informativa"],["product-card","Tarjeta de producto"],["comparison-card","Comparación"],
  ["flow-diagram","Flujo"],["timeline","Cronología"],
] as const) add(`interface.${id}`,"interface",id,name,"main",panel);
for (const [id,name] of [["pixel","Personaje pixel"],["vector","Personaje vectorial"]] as const) {
  add(`character.${id}`,"character",id,name,"secondary",object({name:text(28),action:enumeration(...actorActions)},["name"]),actorActions);
}
add("data.kpi-widget","kpi","kpi-widget","Indicador KPI","secondary",kpi);
add("data.animated-counter","kpi","animated-counter","Contador","secondary",kpi);
for (const [id,name] of [
  ["bar-chart","Barras"],["line-chart","Líneas"],["area-chart","Áreas"],["scatter-plot","Dispersión"],["donut-chart","Anillo"],
  ["ranking","Clasificación"],["heatmap","Mapa de calor"],["pictogram-grid","Pictogramas"],["financial-comparison","Comparación financiera"],
  ["proportional-object-grid","Objetos proporcionales"],
] as const) add(`data.${id}`,"chart",id,name,"main",graph);
for (const [id,name] of [
  ["procedural-city","Ciudad procedural"],["office","Oficina"],["bedroom","Habitación"],["factory","Fábrica"],
  ["warehouse","Almacén"],["data-center","Centro de datos"],
] as const) add(`environment.${id}`,"world",id,name,"main",world);
for (const [id,name] of [
  ["building","Edificio"],["vehicle","Vehículo"],["computer","Computadora"],["mobile-device","Dispositivo móvil"],
  ["industrial-equipment","Equipo industrial"],["presenter","Presentador low-poly"],
] as const) add(`object.${id}`,"world",id,name,"main",world);
const graph3D = object({values:list(num(0,1e9),7),labels:list(text(20),7),unit:text(20),source:text(115),synthetic:{type:"boolean"}},["values","labels","unit","source"]);
add("data.bar-chart-3d","world","bar-chart-3d","Barras 3D","main",graph3D);
add("data.data-driven-building","world","data-driven-building","Alturas según datos","main",graph3D);
catalog.set("interface.notification-banner",{
  family:"notification",variant:"notification-banner",label:"Notificación de flujo",placement:"secondary",
  schema:object({title:text(55),message:text(100),level:enumeration("info","success","warning")},["title","message"]),
  actions:[],version:"1.1.0",review:true,
});

const ajv = new Ajv({strict: true, allErrors: true});
const propValidators = new Map([...catalog].map(([id,definition]) => [id, ajv.compile(definition.schema)]));

export type ResourceReference = {componentId: string; version: string};

export function getDefinition({componentId, version: selected}: ResourceReference) {
  const resource = catalog.get(componentId);
  if (!resource || selected !== resource.version) throw new Error(`Recurso no disponible: ${componentId}@${selected}`);
  return resource;
}

export function validateProps(reference: ResourceReference, props: Props) {
  const resource = getDefinition(reference);
  const validator = propValidators.get(reference.componentId);
  if (!validator?.(props)) throw new Error(`Propiedades inválidas para ${reference.componentId}: ${ajv.errorsText(validator?.errors)}`);
  if (resource.variant === "donut-chart") {
    const data = props.data as {value: number}[];
    if (data.some((row) => row.value < 0) || !data.some((row) => row.value > 0)) throw new Error("Un anillo requiere valores no negativos y un total positivo");
  }
  if (reference.componentId === "data.bar-chart-3d" || reference.componentId === "data.data-driven-building") {
    if ((props.values as number[]).length !== (props.labels as string[]).length) throw new Error("Cada valor tridimensional necesita su etiqueta");
  }
  return resource;
}

export function listDefinitions() {
  return [...catalog.entries()].map(([id, definition]) => ({id, ...definition}));
}
