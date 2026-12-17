export const clamp = (value: number) => Math.min(1, Math.max(0, value));

export function enter(frame: number, duration = 18, start = 0) {
  const linear = clamp((frame - start) / duration);
  return 1 - (1 - linear) ** 3;
}

export function seeded(seed: number, index: number) {
  let value = (seed | 0) ^ Math.imul(index + 1, 0x9e3779b1);
  value = Math.imul(value ^ (value >>> 16), 0x21f0aaad);
  value = Math.imul(value ^ (value >>> 15), 0x735a2d97);
  return ((value ^ (value >>> 15)) >>> 0) / 0x100000000;
}

export const palette = {
  ink: "#081220", panel: "#0d1f2a", white: "#fff7e7", muted: "#afc5c8",
  accent: "#72f1cd", warm: "#ffbb75", blue: "#8eb8ff", border: "#2c4952",
} as const;

export type VisualContext = {
  frame: number;
  fps: number;
  duration: number;
  width: number;
  height: number;
  seed: number;
  camera?: string;
};
