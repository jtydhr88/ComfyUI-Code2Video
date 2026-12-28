export interface Bounds { min?: number; max?: number }
export const ANY: Bounds = { min: undefined, max: undefined }
export interface ScrubRange extends Bounds { step?: number; precision?: number }

export function scrubPrecision ({ precision, step = 0.01 }: ScrubRange): number {
  return precision ?? Math.max(0, Math.min(6, -Math.floor(Math.log10(step) + 1e-9)))
}

export function scrubClamp (v: number, r: ScrubRange): number {
  if (r.min !== undefined) v = Math.max(r.min, v)
  if (r.max !== undefined) v = Math.min(r.max, v)
  return +v.toFixed(Math.max(scrubPrecision(r), 6))
}

export function scrubFormat (v: number, r: ScrubRange): string {
  return String(+v.toFixed(Math.max(scrubPrecision(r), 6)))
}

export function scrubStep (r: ScrubRange, mods: { shiftKey: boolean; altKey: boolean }): number {
  const s = r.step ?? 0.01
  return mods.shiftKey ? s * 10 : mods.altKey ? s * 0.1 : s
}

export function stepForValue (v: number): number {
  const a = Math.abs(v)
  return a >= 100 ? 1 : a >= 10 ? 0.1 : 0.01
}
