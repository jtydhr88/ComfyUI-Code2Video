import { type Bezier, type Easing, easingFn, isHold } from './easing'
import { approxBezier } from './easeEdit'
import type { Key } from './keyframes'

export interface GraphView { x0: number; x1: number; y0: number; y1: number }
export interface GraphBox { w: number; h: number; top: number }
export type GraphPart = 'key' | 'h1' | 'h2'
export interface GraphHit { i: number; part: GraphPart }

export function channelCount (keys: Key[]): number {
  if (!keys.length) return 0
  if (keys.every((k) => typeof k.value === 'number')) return 1
  const first = keys[0].value
  if (!Array.isArray(first) || !first.length || first.length > 4) return 0
  return keys.every((k) => Array.isArray(k.value) && k.value.length === first.length && k.value.every((x) => typeof x === 'number')) ? first.length : 0
}

export function comp (k: Key, c: number, channels: number): number {
  return channels === 1 ? (k.value as number) : (k.value as number[])[c]
}

export function withComp (k: Key, c: number, v: number, channels: number): Key['value'] {
  if (channels === 1) return v
  const out = [...(k.value as number[])]
  out[c] = v
  return out
}

export function segEasing (keys: Key[], i: number, def: Easing | null): Easing | null {
  return keys[i].easing ?? def
}

export function segValue (keys: Key[], i: number, c: number, u: number, channels: number, def: Easing | null): number {
  const a = comp(keys[i], c, channels), b = comp(keys[i + 1], c, channels)
  const e = segEasing(keys, i, def)
  if (isHold(e)) return u >= 1 ? b : a
  return a + (b - a) * easingFn(e)(u)
}

export function graphValueAt (keys: Key[], t: number, c: number, channels: number, def: Easing | null): number {
  if (t <= keys[0].t) return comp(keys[0], c, channels)
  const last = keys[keys.length - 1]
  if (t >= last.t) return comp(last, c, channels)
  let i = 0
  while (i < keys.length - 2 && keys[i + 1].t <= t) i++
  const span = keys[i + 1].t - keys[i].t
  return segValue(keys, i, c, span <= 0 ? 1 : (t - keys[i].t) / span, channels, def)
}

export function frameKeys (keys: Key[], channels: number, visible: Set<number>, def: Easing | null): GraphView {
  if (!keys.length || !channels) return { x0: 0, x1: 2, y0: -0.1, y1: 1.1 }
  let lo = Infinity, hi = -Infinity
  for (let c = 0; c < channels; c++) {
    if (!visible.has(c)) continue
    keys.forEach((k, i) => {
      const v = comp(k, c, channels)
      lo = Math.min(lo, v); hi = Math.max(hi, v)
      if (i < keys.length - 1) for (let s = 1; s < 24; s++) { const y = segValue(keys, i, c, s / 24, channels, def); lo = Math.min(lo, y); hi = Math.max(hi, y) }
    })
  }
  if (!Number.isFinite(lo)) { lo = 0; hi = 1 }
  const span = hi - lo || Math.max(1, Math.abs(hi))
  const t0 = keys[0].t, t1 = keys[keys.length - 1].t
  const tspan = t1 - t0 || 1
  return { x0: t0 - tspan * 0.08, x1: t1 + tspan * 0.08, y0: lo - span * 0.15, y1: hi + span * 0.15 }
}

export function mapper (view: GraphView, box: GraphBox) {
  const ih = box.h - box.top - 4
  return {
    tx: (t: number) => ((t - view.x0) / (view.x1 - view.x0)) * box.w,
    vy: (v: number) => box.top + (1 - (v - view.y0) / (view.y1 - view.y0)) * ih,
    xt: (px: number) => view.x0 + (px / box.w) * (view.x1 - view.x0),
    yv: (py: number) => view.y0 + (1 - (py - box.top) / ih) * (view.y1 - view.y0),
  }
}

export function handleBezier (keys: Key[], i: number, def: Easing | null): { bezier: Bezier; exact: boolean } | null {
  if (i >= keys.length - 1) return null
  return approxBezier(segEasing(keys, i, def))
}

export function handlePoints (keys: Key[], i: number, c: number, channels: number, bz: Bezier): [number, number, number, number] {
  const a = keys[i], b = keys[i + 1]
  const dt = b.t - a.t
  const va = comp(a, c, channels), dv = comp(b, c, channels) - va
  return [a.t + bz[0] * dt, va + bz[1] * dv, a.t + bz[2] * dt, va + bz[3] * dv]
}

export function dragHandle (keys: Key[], i: number, part: 'h1' | 'h2', c: number, channels: number, bz: Bezier, t: number, v: number): Bezier {
  const a = keys[i], b = keys[i + 1]
  const dt = b.t - a.t
  const va = comp(a, c, channels), dv = comp(b, c, channels) - va
  const x = Math.min(1, Math.max(0, dt > 0 ? (t - a.t) / dt : 0))
  const keep = part === 'h1' ? bz[1] : bz[3]
  const y = Math.abs(dv) > 1e-9 ? (v - va) / dv : keep
  const r = (n: number) => Math.round(n * 1000) / 1000
  const out = [...bz] as Bezier
  if (part === 'h1') { out[0] = r(x); out[1] = r(y) } else { out[2] = r(x); out[3] = r(y) }
  return out
}

export function niceStep (raw: number): number {
  if (!(raw > 0)) return 1
  const p = 10 ** Math.floor(Math.log10(raw))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}
