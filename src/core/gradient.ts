import { jsonText } from './keyframes'
import { cssColor, parseColor, type RGBA } from './values'

export type GradientType = 'linear' | 'radial' | 'conic'
export interface Stop { offset: number; color: string }
export interface Gradient { type: GradientType; angle: number; cx: number; cy: number; stops: Stop[] }
export type Fill = { kind: 'solid'; color: string } | { kind: 'gradient'; gradient: Gradient; extra: Record<string, unknown> }

const KNOWN = new Set(['type', 'angle', 'cx', 'cy', 'stops'])

export function parseFill(text: string): Fill {
  const s = (text ?? '').trim()
  if (s.startsWith('{')) {
    try {
      const o = JSON.parse(s) as Record<string, unknown>
      const type = (['linear', 'radial', 'conic'].includes(o.type as string) ? o.type : 'linear') as GradientType
      const raw = Array.isArray(o.stops) ? o.stops : []
      const stops: Stop[] = raw.map((st) => (Array.isArray(st) ? { offset: Number(st[0]), color: String(st[1]) }
        : { offset: Number((st as Stop).offset), color: String((st as Stop).color) }))
        .filter((st) => Number.isFinite(st.offset))
      const extra: Record<string, unknown> = {}
      for (const [k, v] of Object.entries(o)) if (!KNOWN.has(k)) extra[k] = v
      return {
        kind: 'gradient', extra,
        gradient: { type, angle: num(o.angle, type === 'conic' ? 0 : 180), cx: num(o.cx, 0.5), cy: num(o.cy, 0.5), stops: sortStops(stops) },
      }
    } catch {}
  }
  return { kind: 'solid', color: s }
}

const num = (v: unknown, d: number) => (typeof v === 'number' && Number.isFinite(v) ? v : d)

export function sortStops(stops: Stop[]): Stop[] {
  return [...stops].sort((a, b) => a.offset - b.offset)
}

export function formatFill(f: Fill): string {
  if (f.kind === 'solid') return f.color
  const g = f.gradient
  const o: Record<string, unknown> = { type: g.type }
  if (g.type !== 'radial') o.angle = round(g.angle)
  if (g.type !== 'linear') { o.cx = round(g.cx); o.cy = round(g.cy) }
  o.stops = sortStops(g.stops).map((st) => [round(st.offset), st.color])
  return jsonText({ ...o, ...f.extra })
}

const round = (v: number) => Math.round(v * 10000) / 10000

export function colorAt(stops: Stop[], t: number): RGBA {
  const s = sortStops(stops).map((st) => ({ o: st.offset, c: parseColor(st.color) ?? [0, 0, 0, 1] as RGBA }))
  if (!s.length) return [0, 0, 0, 0]
  if (t <= s[0].o) return s[0].c
  for (let i = 0; i < s.length - 1; i++) {
    if (t >= s[i].o && t <= s[i + 1].o) {
      const f = s[i + 1].o === s[i].o ? 0 : (t - s[i].o) / (s[i + 1].o - s[i].o)
      return s[i].c.map((v, j) => v + (s[i + 1].c[j] - v) * f) as RGBA
    }
  }
  return s[s.length - 1].c
}

export function gradientCss(g: Gradient, forceLinear = false): string {
  const stops = sortStops(g.stops).map((st) => `${st.color} ${st.offset * 100}%`).join(', ') || 'transparent, transparent'
  if (forceLinear) return `linear-gradient(90deg, ${stops})`
  if (g.type === 'radial') return `radial-gradient(circle at ${g.cx * 100}% ${g.cy * 100}%, ${stops})`
  if (g.type === 'conic') return `conic-gradient(from ${g.angle}deg at ${g.cx * 100}% ${g.cy * 100}%, ${stops})`
  return `linear-gradient(${g.angle}deg, ${stops})`
}

export function fillCss(f: Fill): string {
  if (f.kind === 'solid') {
    const c = parseColor(f.color)
    return c ? cssColor(c) : 'transparent'
  }
  return gradientCss(f.gradient)
}

export function defaultGradient(color = '#ffffff'): Gradient {
  const c = parseColor(color) ? color : '#ffffff'
  return { type: 'linear', angle: 180, cx: 0.5, cy: 0.5, stops: [{ offset: 0, color: c }, { offset: 1, color: '#000000' }] }
}
