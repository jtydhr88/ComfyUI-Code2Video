export type Bezier = [number, number, number, number]
export type Easing = string | Bezier | { lut: number[] }

const PENNER_NAMES = ['Sine', 'Quad', 'Cubic', 'Quart', 'Quint', 'Expo', 'Circ', 'Back', 'Elastic', 'Bounce']
export const EASINGS: string[] = ['linear', 'hold', 'step', 'ease', 'easeIn', 'easeOut', 'easeInOut',
  ...PENNER_NAMES.flatMap((n) => ['In', 'Out', 'InOut'].map((d) => `ease${d}${n}`))]

export const CSS_BEZIERS: Record<string, Bezier> = {
  linear: [0, 0, 1, 1], ease: [0.25, 0.1, 0.25, 1], easeIn: [0.42, 0, 1, 1], easeOut: [0, 0, 0.58, 1],
  easeInOut: [0.42, 0, 0.58, 1],
}

export function bezierFn(x1: number, y1: number, x2: number, y2: number): (x: number) => number {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by
  const fx = (t: number) => ((ax * t + bx) * t + cx) * t
  const dx = (t: number) => (3 * ax * t + 2 * bx) * t + cx
  return (x) => {
    let t = x
    for (let i = 0; i < 8; i++) {
      const e = fx(t) - x, d = dx(t)
      if (Math.abs(e) < 1e-7 || Math.abs(d) < 1e-7) break
      t -= e / d
    }
    if (Math.abs(fx(t) - x) > 1e-5) {
      let lo = 0, hi = 1
      for (let i = 0; i < 40; i++) { t = (lo + hi) / 2; if (fx(t) < x) lo = t; else hi = t }
    }
    t = Math.min(1, Math.max(0, t))
    return ((ay * t + by) * t + cy) * t
  }
}

const bounceOut = (t: number) => {
  const n = 7.5625, d = 2.75
  if (t < 1 / d) return n * t * t
  if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75
  if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375
  return n * (t -= 2.625 / d) * t + 0.984375
}

const EASE: Record<string, (t: number) => number> = {
  linear: (t) => t, hold: () => 0, step: () => 0,
  ease: bezierFn(0.25, 0.1, 0.25, 1), easeIn: bezierFn(0.42, 0, 1, 1), easeOut: bezierFn(0, 0, 0.58, 1),
  easeInOut: bezierFn(0.42, 0, 0.58, 1),
}
const PENNER: Record<string, (t: number) => number> = {
  Sine: (t) => 1 - Math.cos(t * Math.PI / 2), Quad: (t) => t * t, Cubic: (t) => t ** 3, Quart: (t) => t ** 4,
  Quint: (t) => t ** 5, Expo: (t) => (t === 0 ? 0 : 2 ** (10 * t - 10)), Circ: (t) => 1 - Math.sqrt(1 - t * t),
  Back: (t) => 2.70158 * t ** 3 - 1.70158 * t * t,
  Elastic: (t) => (t === 0 || t === 1 ? t : -(2 ** (10 * t - 10)) * Math.sin((t * 10 - 10.75) * (2 * Math.PI / 3))),
  Bounce: (t) => 1 - bounceOut(1 - t),
}
for (const [n, f] of Object.entries(PENNER)) {
  EASE['easeIn' + n] = f
  EASE['easeOut' + n] = (t) => 1 - f(1 - t)
  EASE['easeInOut' + n] = (t) => (t < 0.5 ? f(2 * t) / 2 : 1 - f(2 - 2 * t) / 2)
}

export function springStep(x0: number, v0: number, target: number, k: number, c: number, m: number, dt: number): [number, number] {
  const y0 = x0 - target
  if (dt <= 0) return [x0, v0]
  if (k <= 0) {
    if (c <= 0) return [x0 + v0 * dt, v0]
    const e = Math.exp(-c / m * dt)
    return [x0 + v0 * m / c * (1 - e), v0 * e]
  }
  const w0 = Math.sqrt(k / m), z = c / (2 * Math.sqrt(k * m))
  if (Math.abs(z - 1) < 1e-6) {
    const e = Math.exp(-w0 * dt), b = v0 + w0 * y0
    return [target + e * (y0 + b * dt), e * (v0 - w0 * b * dt)]
  }
  if (z < 1) {
    const a = z * w0, wd = w0 * Math.sqrt(1 - z * z), e = Math.exp(-a * dt), cs = Math.cos(wd * dt), sn = Math.sin(wd * dt)
    return [target + e * (y0 * cs + (v0 + a * y0) / wd * sn), e * (v0 * cs - (a * v0 + w0 * w0 * y0) / wd * sn)]
  }
  const r = w0 * Math.sqrt(z * z - 1), r1 = -w0 * z + r, r2 = -w0 * z - r
  const c2 = (v0 - r1 * y0) / (r2 - r1), c1 = y0 - c2, e1 = Math.exp(r1 * dt), e2 = Math.exp(r2 * dt)
  return [target + c1 * e1 + c2 * e2, r1 * c1 * e1 + r2 * c2 * e2]
}

function springSettle(k: number, c: number, m: number): number {
  const dt = 1 / 240
  let last = 0
  for (let t = dt; t < 30; t += dt) {
    const [x, v] = springStep(0, 0, 1, k, c, m, t)
    if (Math.abs(1 - x) > 1e-3 || Math.abs(v) > 1e-2) last = t
    else if (t - last > 0.5) break
  }
  return Math.max(last + dt, dt)
}

const NUM = String.raw`[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?`
export const STEPS_RE = /^steps\(\s*(\d+)\s*(?:,\s*(start|end)\s*)?\)$/
export const SPRING_RE = new RegExp(String.raw`^spring\(\s*(${NUM})\s*,\s*(${NUM})\s*(?:,\s*(${NUM})\s*)?\)$`)
export const BEZIER_RE = /^(?:cubic-)?bezier\(([^)]*)\)$/

export function parseSteps(e: string): { n: number; start: boolean } | null {
  const m = e.match(STEPS_RE)
  return m ? { n: Math.max(1, +m[1]), start: m[2] === 'start' } : null
}

export function parseSpring(e: string): { k: number; c: number; m: number } | null {
  const s = e.replace(/\s+/g, '').replace(/,/g, ', ')
  const m = s.match(SPRING_RE)
  return m ? { k: +m[1], c: +m[2], m: m[3] === undefined ? 1 : +m[3] } : null
}

const cache = new Map<string, (t: number) => number>()

export function easingFn(e: Easing | null | undefined): (t: number) => number {
  if (e == null) return EASE.linear
  if (typeof e === 'string' && EASE[e]) return EASE[e]
  const key = JSON.stringify(e)
  let f = cache.get(key)
  if (f) return f
  if (typeof e === 'string') {
    const st = parseSteps(e), sp = parseSpring(e)
    if (st) f = (x) => (x >= 1 ? 1 : Math.min(1, (st.start ? Math.ceil(x * st.n) : Math.floor(x * st.n)) / st.n))
    else if (sp) {
      const T = springSettle(sp.k, sp.c, sp.m)
      f = (x) => (x >= 1 ? 1 : x <= 0 ? 0 : springStep(0, 0, 1, sp.k, sp.c, sp.m, x * T)[0])
    } else f = EASE.linear
  } else if (Array.isArray(e)) f = bezierFn(e[0], e[1], e[2], e[3])
  else if (e && Array.isArray(e.lut)) {
    const a = e.lut
    f = (x) => {
      const n = a.length - 1, p = Math.min(Math.max(x, 0), 1) * n, i = Math.min(Math.floor(p), n - 1)
      return a[i] + (a[i + 1] - a[i]) * (p - i)
    }
  } else f = EASE.linear
  cache.set(key, f)
  return f
}

export function isHold(e: Easing | null | undefined): boolean {
  return e === 'hold' || e === 'step'
}

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

export function easingProblem(e: unknown): string | null {
  if (typeof e === 'string') {
    if (EASINGS.includes(e)) return null
    const st = e.match(STEPS_RE)
    if (st) return +st[1] >= 1 ? null : 'steps needs n >= 1'
    const sp = e.match(SPRING_RE)
    if (sp) {
      const k = +sp[1], c = +sp[2], m = sp[3] === undefined ? 1 : +sp[3]
      return k > 0 && c >= 0 && m > 0 ? null : 'spring needs stiffness > 0, damping >= 0, mass > 0'
    }
    return `unknown easing ${JSON.stringify(e)}`
  }
  if (Array.isArray(e) && e.length === 4 && e.every(isNum)) {
    return e[0] >= 0 && e[0] <= 1 && e[2] >= 0 && e[2] <= 1 ? null : 'bezier x1 and x2 must be within 0-1'
  }
  if (e && typeof e === 'object' && !Array.isArray(e) && Object.keys(e).length === 1 && Array.isArray((e as { lut: unknown }).lut)) {
    const lut = (e as { lut: unknown[] }).lut
    if (lut.length >= 2 && lut.every(isNum)) return null
  }
  return 'easing must be a name, bezier(x1, y1, x2, y2), steps(n[, start|end]), spring(stiffness, damping[, mass]), [x1, y1, x2, y2] or {lut: [...]}'
}

export function parseEasing(text: string): Easing {
  const s = text.trim()
  const m = s.match(BEZIER_RE)
  let out: Easing
  if (m) {
    const nums = m[1].split(',').map((x) => x.trim()).map((x) => (/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? +x : NaN))
    if (nums.length !== 4 || nums.some((x) => Number.isNaN(x))) throw new Error(`bezier needs 4 numbers: ${s}`)
    out = nums as Bezier
  } else if (s.startsWith('steps(') || s.startsWith('spring(')) {
    out = s.replace(/\s+/g, '').replace(/,/g, ', ')
  } else out = s
  const err = easingProblem(out)
  if (err) throw new Error(err)
  return out
}

export function looksLikeEasing(text: string): boolean {
  const s = text.trim()
  return EASINGS.includes(s) || BEZIER_RE.test(s) || STEPS_RE.test(s) || SPRING_RE.test(s.replace(/\s+/g, ''))
}

export function fmtNum(x: number): string {
  if (Number.isInteger(x)) return String(x)
  return String(+x.toPrecision(12))
}

export function formatEasing(e: Easing): string | null {
  if (typeof e === 'string') return e
  if (Array.isArray(e)) return `bezier(${e.map(fmtNum).join(', ')})`
  return null
}

export function easingBezier(e: Easing | null | undefined): Bezier | null {
  if (e == null) return [0, 0, 1, 1]
  if (Array.isArray(e)) return e
  if (typeof e === 'string' && CSS_BEZIERS[e]) return CSS_BEZIERS[e]
  return null
}

export function easingLabel(e: Easing | null | undefined): string {
  if (e == null) return 'linear'
  if (typeof e === 'string') return e
  if (Array.isArray(e)) return `bezier(${e.map((x) => +x.toFixed(3)).join(', ')})`
  return 'curve'
}

export const EASING_GROUPS: { label: string; names: string[] }[] = [
  { label: 'Basic', names: ['linear', 'hold', 'ease', 'easeIn', 'easeOut', 'easeInOut'] },
  ...PENNER_NAMES.map((n) => ({ label: n, names: ['In', 'Out', 'InOut'].map((d) => `ease${d}${n}`) })),
]
