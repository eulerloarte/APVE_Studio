import { parseContract, type CreativePlan } from "@apve/contracts";
import data from "../../../examples/narrated-templates/3d-data-storytelling.json";
import business from "../../../examples/narrated-templates/business-automation.json";
import technology from "../../../examples/narrated-templates/technology-motion.json";

const examples = {
  "template.technology": technology,
  "template.business": business,
  "template.data-story": data,
};

export type ExampleId = keyof typeof examples;
export const presetVersion = "2.0.0";
export interface Example {
  id: ExampleId;
  version: typeof presetVersion;
  plan: CreativePlan;
}

function isExampleId(id: string): id is ExampleId {
  return Object.hasOwn(examples, id);
}

export function getExample(id: string): Example | undefined {
  if (!isExampleId(id)) return undefined;
  return { id, version: presetVersion, plan: structuredClone(parseContract("creative-plan", examples[id])) };
}

export function listExamples(): Example[] {
  return Object.keys(examples).filter(isExampleId).map((id) => ({
    id, version: presetVersion, plan: structuredClone(parseContract("creative-plan", examples[id])),
  }));
}
