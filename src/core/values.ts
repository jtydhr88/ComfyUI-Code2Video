import { NAMED } from './colorNames'

export type RGBA = [number, number, number, number]

function hsl(h: number, s: number, l: number): [number, number, number] {
  const a = s * Math.min(l, 1 - l)
  const f = (n: number) => {
    const k = (n + h / 30) % 12
    return 255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))
  }
  return [f(0), f(8), f(4)]
}

export function parseColor(s: unknown): RGBA | null {
  if (typeof s !== 'string') return null
  const t = s.trim().toLowerCase()
  if (NAMED[t]) return parseColor(NAMED[t])
  let m = t.match(/^#([0-9a-f]{3,8})$/)
  if (m && [3, 4, 6, 8].includes(m[1].length)) {
    let h = m[1]
    if (h.length <= 4) h = [...h].map((c) => c + c).join('')
    const n = [0, 2, 4, 6].map((i) => (i < h.length ? parseInt(h.slice(i, i + 2), 16) : 255))
    return [n[0], n[1], n[2], n[3] / 255]
  }
  m = t.match(/^(rgba?|hsla?)\(([^)]*)\)$/)
  if (!m) return null
  const parts = m[2].split(/[\s,/]+/).filter(Boolean)
  const num = (p: string, scale: number) => (p.endsWith('%') ? (parseFloat(p) / 100) * scale : parseFloat(p))
  if (parts.length < 3 || parts.some((p) => Number.isNaN(parseFloat(p)))) return null
  const alpha = parts.length > 3 ? num(parts[3], 1) : 1
  if (m[1].startsWith('rgb')) return [num(parts[0], 255), num(parts[1], 255), num(parts[2], 255), alpha]
  const [r, g, b] = hsl(parseFloat(parts[0]), num(parts[1], 1) / (parts[1].endsWith('%') ? 1 : 100), num(parts[2], 1) / (parts[2].endsWith('%') ? 1 : 100))
  return [r, g, b, alpha]
}

const hex2 = (v: number) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, '0')

export function toHex(c: RGBA, withAlpha = true): string {
  const a = Math.round(c[3] * 255)
  return `#${hex2(c[0])}${hex2(c[1])}${hex2(c[2])}${withAlpha && a < 255 ? hex2(a) : ''}`
}

export function cssColor(c: RGBA): string {
  return `rgba(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])},${+c[3].toFixed(4)})`
}

export function isColor(v: unknown): boolean {
  return parseColor(v) !== null
}

export function lerpValue<T>(a: T, b: T, k: number): T {
  if (typeof a === 'number' && typeof b === 'number') return (a + (b - a) * k) as T
  if (Array.isArray(a) && Array.isArray(b) && a.length === b.length) return a.map((v, i) => lerpValue(v, b[i], k)) as T
  if (typeof a === 'string' && typeof b === 'string') {
    const ca = parseColor(a), cb = parseColor(b)
    if (ca && cb) return cssColor(ca.map((v, i) => v + (cb[i] - v) * k) as RGBA) as T
  }
  return k < 1 ? a : b
}

export function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v))
}
