import { colorAt, defaultGradient, type Fill, type Gradient, type GradientType, sortStops } from './gradient'
import { toHex } from './values'

export type FillKind = 'solid' | GradientType
export const FILL_KINDS: FillKind[] = ['solid', 'linear', 'radial', 'conic']

export function fillKind (f: Fill): FillKind {
  return f.kind === 'solid' ? 'solid' : f.gradient.type
}

export function withKind (f: Fill, k: FillKind): Fill {
  if (k === fillKind(f)) return f
  if (k === 'solid') return { kind: 'solid', color: f.kind === 'gradient' ? f.gradient.stops[0]?.color || '#ffffff' : '#ffffff' }
  if (f.kind === 'solid') {
    const g = defaultGradient(f.color)
    g.type = k
    if (k === 'conic') g.angle = 0
    return { kind: 'gradient', gradient: g, extra: {} }
  }
  const g: Gradient = { ...f.gradient, type: k }
  if (k === 'conic' && g.angle === 180) g.angle = 0
  if (k === 'linear' && g.angle === 0) g.angle = 180
  return { ...f, gradient: g }
}

const r3 = (v: number) => Math.round(v * 1000) / 1000

export function addStop (g: Gradient, offset: number): { gradient: Gradient; index: number } {
  const stop = { offset: r3(Math.min(1, Math.max(0, offset))), color: toHex(colorAt(g.stops, offset)) }
  const stops = sortStops([...g.stops, stop])
  return { gradient: { ...g, stops }, index: stops.indexOf(stop) }
}

export function removeStop (g: Gradient, i: number): { gradient: Gradient; index: number } {
  if (g.stops.length <= 2) return { gradient: g, index: i }
  return { gradient: { ...g, stops: g.stops.filter((_, j) => j !== i) }, index: Math.max(0, i - 1) }
}

export function moveStop (g: Gradient, i: number, offset: number): Gradient {
  return { ...g, stops: g.stops.map((s, j) => (j === i ? { ...s, offset: r3(Math.min(1, Math.max(0, offset))) } : s)) }
}

export function resortStops (g: Gradient, i: number): { gradient: Gradient; index: number } {
  const cur = g.stops[i]
  const stops = sortStops(g.stops)
  return { gradient: { ...g, stops }, index: Math.max(0, stops.indexOf(cur)) }
}

export function reverseStops (g: Gradient): Gradient {
  return { ...g, stops: sortStops(g.stops.map((s) => ({ ...s, offset: r3(1 - s.offset) }))) }
}

export function fillSummary (f: Fill): { kind: FillKind; stops: number; text: string } {
  return f.kind === 'gradient' ? { kind: f.gradient.type, stops: f.gradient.stops.length, text: '' } : { kind: 'solid', stops: 0, text: f.color }
}
