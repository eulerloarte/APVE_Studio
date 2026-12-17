import { typologies, type Typology } from "@apve/contracts";

const language: Record<Typology, string> = {
  "tecnico-consola": "Muestra la operación en código, consola o interfaz y su resultado verificable.",
  "historia-tecnologica": "Usa hitos, cronología y continuidad de época. Sustenta fechas, empresas y personajes con las fuentes del brief.",
  "comparativa-negocios": "Contrasta alternativas con los mismos criterios, encuadres comparables y diferencias visibles.",
  "analisis-y-guia": "Organiza la información en pasos, un mapa o un gráfico. Si hay métricas, conserva unidades, escala y fuente.",
};

export const nicheGuidance = typologies.map((type) => `${type}: ${language[type]}`);
