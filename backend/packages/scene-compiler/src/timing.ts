const timebase = 1_000_000n;

export function timeFrame(microseconds: number, fps: number, rounding: "floor"|"ceil"|"nearest"): number {
  if (!Number.isSafeInteger(microseconds) || microseconds < 0 || !Number.isInteger(fps) || fps < 1 || fps > 120) {
    throw new RangeError("Tiempo o velocidad de fotogramas inválidos");
  }
  const scale = BigInt(microseconds) * BigInt(fps);
  const offset = rounding === "floor" ? 0n : rounding === "ceil" ? timebase - 1n : timebase / 2n;
  return Number((scale + offset) / timebase);
}
