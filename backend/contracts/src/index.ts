import type { ErrorObject, ValidateFunction } from "ajv";
import { Ajv2020 } from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { z } from "zod";
import { schemas } from "../generated/schemas.js";
import type { ContractTypes } from "../generated/types.js";
import type { JsonObject, TemplateProfile } from "../generated/types.js";

export type * from "../generated/types.js";
export { schemas as contractDocuments };
export { normalizeTypologies, typologies } from "./typologies.js";

export type ContractName = keyof ContractTypes;

const ajv = new Ajv2020({ allErrors: true, ownProperties: true, strict: true });
addFormats(ajv);
for (const schema of Object.values(schemas)) {
  ajv.addSchema(schema);
}

function isContractName(name: string): name is ContractName {
  return name !== "common" && Object.hasOwn(schemas, name);
}

export const contractNames = Object.freeze(Object.keys(schemas).filter(isContractName));

export function getContractSchema(name: ContractName) {
  if (!isContractName(name)) throw new Error(`Unknown APVE contract: ${name}`);
  return schemas[name];
}

function validator(name: ContractName): ValidateFunction {
  const validate = ajv.getSchema(getContractSchema(name).$id);
  if (!validate) throw new Error(`Unavailable APVE contract: ${name}`);
  return validate;
}

export class ContractValidationError extends Error {
  readonly issues: readonly ErrorObject[];

  constructor(name: ContractName, issues: readonly ErrorObject[]) {
    const detail = issues
      .slice(0, 8)
      .map((issue) => `${issue.instancePath || "/"}: ${issue.message ?? issue.keyword}`)
      .join(" | ");
    super(`Invalid ${name}: ${detail}`);
    this.name = "ContractValidationError";
    this.issues = [...issues];
  }
}

export function validateContract<Name extends ContractName>(
  name: Name,
  value: unknown,
): value is ContractTypes[Name] {
  return validator(name)(value);
}

export function assertContract<Name extends ContractName>(
  name: Name,
  value: unknown,
): asserts value is ContractTypes[Name] {
  const validate = validator(name);
  if (!validate(value)) {
    throw new ContractValidationError(name, validate.errors ?? []);
  }
}

export function parseContract<Name extends ContractName>(
  name: Name,
  value: unknown,
): ContractTypes[Name] {
  assertContract(name, value);
  return value;
}

export function assertContractDefinition(name: ContractName, definition: string, value: unknown): void {
  const ref = `${getContractSchema(name).$id}#/$defs/${definition}`;
  const validate = ajv.getSchema(ref) ?? ajv.compile({ $ref: ref });
  if (!validate(value)) throw new ContractValidationError(name, validate.errors ?? []);
}

export function assertTemplateParameters(profile:TemplateProfile,value:JsonObject):void {
  const validate=ajv.compile(profile.parameterSchema);
  if(validate(value))return;
  const issue=validate.errors?.[0];
  const properties=profile.parameterSchema.properties;
  const key=issue?.instancePath.split("/")[1] || issue?.params.missingProperty;
  const field=typeof key==="string" && properties && typeof properties==="object" && !Array.isArray(properties) ? properties[key] : undefined;
  const title=field && typeof field==="object" && !Array.isArray(field) ? field.title : key;
  throw new Error(`Parámetro «${String(title ?? "plantilla")}» inválido. ${issue?.message ?? ""}`);
}

function issuePath(issue: ErrorObject): (number | string)[] {
  const path: (number | string)[] = issue.instancePath
    .split("/")
    .slice(1)
    .map((segment) => {
      const key = segment.replaceAll("~1", "/").replaceAll("~0", "~");
      return /^\d+$/.test(key) ? Number(key) : key;
    });
  const missing: unknown = issue.params.missingProperty;
  const unexpected: unknown = issue.params.additionalProperty;
  if (typeof missing === "string") path.push(missing);
  if (typeof unexpected === "string") path.push(unexpected);
  return path;
}

export function contractZod<Name extends ContractName>(name: Name): z.ZodType<ContractTypes[Name]> {
  const validate = validator(name);
  return z.unknown().transform((input, context) => {
    if (validate(input)) return input as ContractTypes[Name];
    for (const issue of validate.errors ?? []) {
      context.addIssue({
        code: "custom",
        message: issue.message ?? issue.keyword,
        path: issuePath(issue),
      });
    }
    return z.NEVER;
  });
}
