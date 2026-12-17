import { schemas } from "../generated/schemas.js";
import type { LegacyTypology, Typology } from "../generated/types.js";

export const typologies = Object.freeze(schemas["narrative-profile"].$defs.Typology.enum as Typology[]);

const historical = {
  programacion: "tecnico-consola",
  "inteligencia-artificial": "tecnico-consola",
  emprendimiento: "comparativa-negocios",
  finanzas: "analisis-y-guia",
  "visualizacion-de-datos": "analisis-y-guia",
  divulgacion: "analisis-y-guia",
  hibrido: null,
} satisfies Record<LegacyTypology, Typology | null>;

const equivalents = new Map<string, Typology | null>([
  ...typologies.map((type) => [type, type] as const),
  ...Object.entries(historical),
]);

export function normalizeTypologies(values: readonly string[]): Typology[] {
  const niches = new Set<Typology>();
  for (const value of values) {
    const niche = equivalents.get(value);
    if (niche) niches.add(niche);
  }
  return [...niches];
}
