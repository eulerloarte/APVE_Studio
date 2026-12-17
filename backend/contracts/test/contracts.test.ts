import { describe, expect, test } from "vitest";
import invalid from "../fixtures/invalid.json";
import valid from "../fixtures/valid.json";
import {
  ContractValidationError,
  assertTemplateParameters,
  type ContractName,
  contractNames,
  contractZod,
  parseContract,
  validateContract,
} from "../src/index.js";

test("validates the parameter schema advertised by a template", () => {
  const profile = {
    acceptedInputs: ["literal" as const], styleProfile: "APVE", fixed: [], substitutable: [],
    capabilities: [], restrictions: [],
    parameterSchema: {
      type: "object", additionalProperties: false, required: ["s1.l1.text"],
      properties: {"s1.l1.text": {title: "Apertura", type: "string", minLength: 1, maxLength: 8}},
    },
  };
  expect(() => assertTemplateParameters(profile, {"s1.l1.text": "Nuevo"})).not.toThrow();
  expect(() => assertTemplateParameters(profile, {})).toThrow(/Apertura/);
  expect(() => assertTemplateParameters(profile, {"s1.l1.text": "Texto largo"})).toThrow(/Apertura/);
});

describe("JSON Schema contract parity", () => {
  test("fixtures cover every published contract", () => {
    expect(new Set(valid.map((fixture) => fixture.contract))).toEqual(new Set(contractNames));
    expect(new Set(invalid.map((fixture) => fixture.contract))).toEqual(new Set(contractNames));
  });

  for (const fixture of valid) {
    test(`${fixture.contract} accepts ${fixture.label}`, () => {
      const name = fixture.contract as ContractName;
      expect(validateContract(name, fixture.value)).toBe(true);
      expect(parseContract(name, fixture.value)).toEqual(fixture.value);
      expect(contractZod(name).parse(fixture.value)).toEqual(fixture.value);
    });
  }

  for (const fixture of invalid) {
    test(`${fixture.contract} rejects ${fixture.label}`, () => {
      const name = fixture.contract as ContractName;
      expect(validateContract(name, fixture.value)).toBe(false);
      expect(() => parseContract(name, fixture.value)).toThrow(ContractValidationError);
      expect(contractZod(name).safeParse(fixture.value).success).toBe(false);
    });
  }

  test("form failures expose field paths", () => {
    const result = contractZod("production-brief").safeParse({ schemaVersion: "1.0.0" });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.path)).toContainEqual(["targetDurationSeconds"]);
    }
  });
});
