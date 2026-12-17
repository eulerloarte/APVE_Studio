import type {Dataset,JsonObject} from "@apve/contracts";

function record(input: unknown): input is JsonObject {
  return input !== null && typeof input === "object" && !Array.isArray(input);
}

function selection(dataset: Dataset, indices: unknown) {
  if (indices === undefined) return dataset.rows;
  if (!Array.isArray(indices) || !indices.length || !indices.every((index: unknown) =>
    typeof index === "number" && Number.isInteger(index) && index >= 0 && index < dataset.rows.length,
  ) || new Set(indices).size !== indices.length) throw new Error("La selección de filas es inválida.");
  return indices.map((index: number) => dataset.rows[index]!);
}

export function datasetProps(id: string, input: JsonObject, datasets: Map<string, Dataset>): JsonObject {
  if (!Object.hasOwn(input, "dataset")) return input;
  if (!id.startsWith("data.") || !record(input.dataset)) throw new Error("Esta capa no admite una referencia a datos.");
  const {dataset: binding, ...props} = input;
  const {id: datasetId, valueKey, labelKey, xKey, rowIndices} = binding;
  if (Object.keys(binding).some((key) => !["id", "labelKey", "valueKey", "xKey", "rowIndices"].includes(key))) {
    throw new Error("La selección de datos tiene campos desconocidos.");
  }
  const table = typeof datasetId === "string" ? datasets.get(datasetId) : undefined;
  if (!table?.source?.name) throw new Error("El conjunto de datos no existe o carece de una fuente.");
  const column = table.columns.find((item) => item.key === valueKey && item.kind === "number");
  if (!column || typeof valueKey !== "string") throw new Error("Elige una columna numérica para los valores.");
  const unit = column.unit ?? props.unit;
  if (typeof unit !== "string" || !unit.trim() || (column.unit && props.unit && props.unit !== column.unit)) {
    throw new Error("El gráfico requiere una unidad que coincida con los datos.");
  }
  const rows = selection(table, rowIndices);
  const count = id === "data.kpi-widget" || id === "data.animated-counter";
  const threeD = id === "data.bar-chart-3d" || id === "data.data-driven-building";
  if (rows.length === 0 || (count ? rows.length !== 1 : rows.length > (threeD ? 7 : 8))) {
    throw new Error(count ? "El indicador requiere una fila." : "Selecciona un conjunto de filas que quepa en el gráfico.");
  }
  if (["data","values","value","labels"].some((key) => Object.hasOwn(props, key))) {
    throw new Error("La capa combina una referencia a datos y valores escritos directamente.");
  }
  if (!count && (typeof labelKey !== "string" || !table.columns.some((item) => item.key === labelKey))) {
    throw new Error("Elige una columna para las etiquetas.");
  }
  if (xKey !== undefined && (id !== "data.scatter-plot" || !table.columns.some((item) => item.key === xKey && item.kind === "number"))) {
    throw new Error("El eje horizontal requiere una columna numérica en un diagrama de dispersión.");
  }
  const values = rows.map((row) => {
    const value = row[valueKey];
    if (typeof value !== "number" || !Number.isFinite(value)) throw new Error("El valor estadístico está vacío o no es numérico.");
    return value;
  });
  const source = table.source.name;
  if (count) return {...props, value: values[0]!, label: props.label ?? column.label, source, unit};

  const labels = rows.map((row) => {
    const text = typeof labelKey === "string" ? row[labelKey] : undefined;
    if (typeof text !== "string" && typeof text !== "number") throw new Error("El gráfico tiene etiquetas vacías.");
    return String(text);
  });
  if (new Set(labels).size !== labels.length) throw new Error("El gráfico tiene etiquetas duplicadas.");
  if (threeD) return {...props, values, labels, source, unit};

  const data = rows.map((row, index) => {
    const x = typeof xKey === "string" ? row[xKey] : undefined;
    if (xKey !== undefined && (typeof x !== "number" || !Number.isFinite(x))) throw new Error("El eje horizontal contiene valores vacíos.");
    return {label: labels[index]!, value: values[index]!, ...(x === undefined ? {} : {x})};
  });
  return {...props, title: props.title ?? table.title, data, source, unit};
}
