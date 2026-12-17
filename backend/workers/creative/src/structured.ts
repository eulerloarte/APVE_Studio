import { assertContractDefinition, contractDocuments, parseContract, type CinematicShotBatch, type CreativeNarrative, type CreativePlan, type CreativeScene, type GlobalVisualDirection, type QualityReport } from "@apve/contracts";
import { Ajv2020 } from "ajv/dist/2020.js";

interface SourceSchema {
  $id?: string;
  $ref?: string;
  $defs?: Record<string, SourceSchema>;
  type?: string;
  properties?: Record<string, SourceSchema>;
  required?: string[];
  additionalProperties?: boolean | SourceSchema;
  items?: SourceSchema;
  anyOf?: SourceSchema[];
  enum?: string[];
  const?: string;
}

type Shape = Record<string, unknown>;
type RecordValue = Record<string, unknown>;
type Codec = { schema: Shape; decode: (input: unknown) => unknown; encode: (input: unknown) => unknown };
export type Output<T> = { schema: Shape; decode: (input: unknown) => T; encode: (input: T) => unknown };
const byId = new Map<string, SourceSchema>(Object.values(contractDocuments).map((document) => [document.$id, document]));
const typologyDefinitions = contractDocuments["narrative-profile"].$defs;
const ajv = new Ajv2020({ strict: true, allErrors: true, ownProperties: true });
const identity = (value: unknown) => value;

function object(value: unknown): RecordValue {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error("La salida creativa requiere un objeto JSON");
  }
  return value as RecordValue;
}

function resolve(source: string, base: string): { document: SourceSchema; id: string } {
  const [id, fragment] = new URL(source, base).href.split("#");
  const root = id === undefined ? undefined : byId.get(id);
  const document = fragment ? root?.$defs?.[fragment.replace(/^\/\$defs\//, "")] : root;
  if (!document || !id) throw new Error(`Referencia de contrato no resuelta: ${source}`);
  return { document, id };
}

function strictCodec(source: SourceSchema, base: string): Codec {
  if (source.$ref) {
    const reference = resolve(source.$ref, base);
    const document = reference.document === typologyDefinitions.StoredTypology
      ? typologyDefinitions.Typology : reference.document;
    return strictCodec(document, reference.id);
  }
  if (source.anyOf) {
    const branch = source.anyOf.find((item) => item.type !== "null");
    if (!branch || source.anyOf.length !== 2 || !source.anyOf.some((item) => item.type === "null")) {
      throw new Error("Unión creativa fuera del subconjunto soportado");
    }
    const member = strictCodec(branch, base);
    return {
      schema: { anyOf: [member.schema, { type: "null" }] },
      decode: (input) => input === null ? null : member.decode(input),
      encode: (input) => input === null ? null : member.encode(input),
    };
  }
  if (source.type === "object" && source.additionalProperties !== false) {
    return {
      schema: { type: "string", description: "Objeto JSON serializado. Usa las propiedades permitidas del recurso aplicable." },
      decode: (input) => {
        if (typeof input !== "string" || input.length > 32000) throw new Error("Propiedades serializadas inválidas");
        return object(JSON.parse(input));
      },
      encode: (input) => JSON.stringify(object(input)),
    };
  }
  if (source.type === "object" && source.properties) {
    const fields = Object.entries(source.properties).map(([key, field]) => ({
      key, member: strictCodec(field, base), optional: !source.required?.includes(key),
    }));
    return {
      schema: {
        type: "object", additionalProperties: false, required: fields.map(({ key }) => key),
        properties: Object.fromEntries(fields.map(({ key, member, optional }) => [
          key, optional ? { anyOf: [member.schema, { type: "null" }] } : member.schema,
        ])),
      },
      decode: (input) => {
        const value = object(input);
        return Object.fromEntries(fields.filter(({ key, optional }) => !optional || value[key] !== null)
          .map(({ key, member }) => [key, member.decode(value[key])]));
      },
      encode: (input) => {
        const value = object(input);
        return Object.fromEntries(fields.map(({ key, member, optional }) => [
          key, optional && value[key] === undefined ? null : member.encode(value[key]),
        ]));
      },
    };
  }
  if (source.type === "array" && source.items) {
    const element = strictCodec(source.items, base);
    function map(input: unknown, convert: Codec["decode"]) {
      if (!Array.isArray(input)) throw new Error("La salida creativa requiere un arreglo JSON");
      return input.map(convert);
    }
    return { schema: { type: "array", items: element.schema }, decode: (input) => map(input, element.decode), encode: (input) => map(input, element.encode) };
  }
  return {
    schema: { type: source.type ?? "string", ...(source.enum ? { enum: source.enum } : source.const ? { enum: [source.const] } : {}) },
    decode: identity, encode: identity,
  };
}

function output<T>(source: SourceSchema, id: string, parse: (value: unknown) => T): Output<T> {
  const codec = strictCodec(source, id);
  const valid = ajv.compile(codec.schema);
  return {
    schema: codec.schema,
    encode: (value) => codec.encode(value),
    decode: (value) => {
      if (!valid(value)) throw new Error(`Salida estructurada inválida: ${ajv.errorsText(valid.errors)}`);
      return parse(codec.decode(value));
    },
  };
}

const planSource = contractDocuments["creative-plan"];
// The provider suggests intent and scene compositions. The orchestrator owns
// source text, datasets and the resolved narrative graph.
const {narrativeLayout: _layout, datasets: _datasets, cinematic: _cinematic, ...proposalProperties} = planSource.properties;
const {narrativeTrace: _trace, ...proposalSceneProperties} = planSource.$defs.CreativeScene.properties;
void [_layout,_datasets,_cinematic,_trace];
const proposalScene={...planSource.$defs.CreativeScene,properties:proposalSceneProperties};
const proposal={...planSource,properties:{...proposalProperties,scenes:{...planSource.properties.scenes,items:proposalScene}}};
const reportSource = contractDocuments["quality-report"];
const narrativeSource = contractDocuments["creative-narrative"];
const cinematicSource = contractDocuments["cinematic-plan"];
function cinematicSection<T>(name: "GlobalVisualDirection" | "CinematicShotBatch") {
  return output<T>(cinematicSource.$defs[name], cinematicSource.$id, (value) => {
    assertContractDefinition("cinematic-plan", name, value);
    return value as T;
  });
}

export const cinematicOutput = {
  direction: cinematicSection<GlobalVisualDirection>("GlobalVisualDirection"),
  shots: cinematicSection<CinematicShotBatch>("CinematicShotBatch"),
};
const visualKeys = ["id", "layers", "environment", "camera", "transition", "anchors"] as const;
type VisualScene = Pick<CreativeScene, (typeof visualKeys)[number]>;
const visualScene: SourceSchema = {
  type: "object",
  additionalProperties: false,
  properties: Object.fromEntries(visualKeys.map((key) => [key, proposalSceneProperties[key]])),
  required: ["id", "layers"],
};
const visualPlan = output<{ scenes: VisualScene[] }>({
  type: "object", additionalProperties: false, required: ["scenes"],
  properties: { scenes: { type: "array", items: visualScene } },
}, planSource.$id, (value) => value as { scenes: VisualScene[] });
const visualRepair = output<VisualScene>(visualScene, planSource.$id, (value) => value as VisualScene);

function applyVisualFields(locked: CreativePlan, patch: VisualScene): CreativeScene {
  const scene = locked.scenes.find(({ id }) => id === patch.id);
  if (!scene) throw new Error("La composición debe usar los identificadores de la narrativa validada.");
  return { ...scene, ...patch };
}

export const creativeOutput = {
  compositionSchema: visualPlan.schema,
  compositionRepairSchema: visualRepair.schema,
  composition(locked: CreativePlan): Output<CreativePlan> {
    return {
      schema: visualPlan.schema, encode: visualPlan.encode,
      decode: (value) => parseContract("creative-plan", {
        ...locked, scenes: visualPlan.decode(value).scenes.map((patch) => applyVisualFields(locked, patch)),
      }),
    };
  },
  compositionRepair(locked: CreativePlan): Output<CreativeScene> {
    return {
      schema: visualRepair.schema, encode: visualRepair.encode,
      decode: (value) => {
        const scene = applyVisualFields(locked, visualRepair.decode(value));
        return parseContract("creative-plan", {...locked, scenes:[scene]}).scenes[0]!;
      },
    };
  },
  narrative: output<CreativeNarrative>(narrativeSource, narrativeSource.$id, (value) => parseContract("creative-narrative", value)),
  plan: output<CreativePlan>(proposal, planSource.$id, (value) => parseContract("creative-plan", value)),
  repair: output<CreativeScene>(proposalScene, planSource.$id, (value) => {
    const plan = parseContract("creative-plan", { schemaVersion: "1.0.0", title: "Revisión", narrative: "Revisión", scenes: [value] });
    const result = plan.scenes[0];
    if (!result) throw new Error("El resultado carece de la escena corregida");
    return result;
  }),
  review: output<QualityReport>(reportSource, reportSource.$id, (value) => parseContract("quality-report", value)),
};
