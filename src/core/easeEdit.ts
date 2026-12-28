import { type Bezier, type Easing, EASINGS, easingBezier, easingFn, fmtNum, formatEasing, isHold, parseEasing, parseSpring, parseSteps } from './easing'

export type EaseMode = 'preset' | 'bezier' | 'steps' | 'spring'
export const EASE_MODES: EaseMode[] = ['preset', 'bezier', 'steps', 'spring']

export function easeMode (e: Easing | null): EaseMode {
  if (Array.isArray(e)) return 'bezier'
  if (typeof e === 'string' && parseSteps(e)) return 'steps'
  if (typeof e === 'string' && parseSpring(e)) return 'spring'
  return 'preset'
}

export function enterMode (m: EaseMode, current: Easing | null): Easing | null {
  if (m === 'bezier') return (easingBezier(current) ?? [0.42, 0, 0.58, 1]).map((v) => +v.toFixed(3)) as Bezier
  if (m === 'steps') return 'steps(4)'
  if (m === 'spring') return 'spring(170, 12, 1)'
  return null
}

export const stepsText = (n: number, start: boolean) => `steps(${n}${start ? ', start' : ''})`
export const springText = (k: number, c: number, m: number) => `spring(${fmtNum(k)}, ${fmtNum(c)}, ${fmtNum(m)})`

export function easeY (e: Easing | null, x: number): number {
  return isHold(e) ? (x >= 1 ? 1 : 0) : easingFn(e)(x)
}

export function curvePath (e: Easing | null, n = 40): string {
  return Array.from({ length: n + 1 }, (_, i) => `${i ? 'L' : 'M'}${(i / n).toFixed(3)} ${(1 - easeY(e, i / n)).toFixed(3)}`).join('')
}

export function yRange (e: Easing | null): [number, number] {
  let lo = 0, hi = 1
  for (let i = 0; i <= 100; i++) { const y = easeY(e, i / 100); lo = Math.min(lo, y); hi = Math.max(hi, y) }
  if (Array.isArray(e)) { lo = Math.min(lo, e[1], e[3]); hi = Math.max(hi, e[1], e[3]) }
  return [Math.min(lo, -0.1), Math.max(hi, 1.1)]
}

export function moveHandle (bz: Bezier, which: 0 | 1, x: number, y: number, snap: boolean): Bezier {
  const r = (v: number) => (snap ? Math.round(v * 20) / 20 : Math.round(v * 1000) / 1000)
  const out = [...bz] as Bezier
  out[which * 2] = r(Math.min(1, Math.max(0, x)))
  out[which * 2 + 1] = r(y)
  return out
}

const PENNER_BEZIERS: Record<string, Bezier> = {
  easeInSine: [0.12, 0, 0.39, 0], easeOutSine: [0.61, 1, 0.88, 1], easeInOutSine: [0.37, 0, 0.63, 1],
  easeInQuad: [0.11, 0, 0.5, 0], easeOutQuad: [0.5, 1, 0.89, 1], easeInOutQuad: [0.45, 0, 0.55, 1],
  easeInCubic: [0.32, 0, 0.67, 0], easeOutCubic: [0.33, 1, 0.68, 1], easeInOutCubic: [0.65, 0, 0.35, 1],
  easeInQuart: [0.5, 0, 0.75, 0], easeOutQuart: [0.25, 1, 0.5, 1], easeInOutQuart: [0.76, 0, 0.24, 1],
  easeInQuint: [0.64, 0, 0.78, 0], easeOutQuint: [0.22, 1, 0.36, 1], easeInOutQuint: [0.83, 0, 0.17, 1],
  easeInExpo: [0.7, 0, 0.84, 0], easeOutExpo: [0.16, 1, 0.3, 1], easeInOutExpo: [0.87, 0, 0.13, 1],
  easeInCirc: [0.55, 0, 1, 0.45], easeOutCirc: [0, 0.55, 0.45, 1], easeInOutCirc: [0.85, 0, 0.15, 1],
  easeInBack: [0.36, 0, 0.66, -0.56], easeOutBack: [0.34, 1.56, 0.64, 1], easeInOutBack: [0.68, -0.6, 0.32, 1.6],
}

export function approxBezier (e: Easing | null | undefined): { bezier: Bezier; exact: boolean } {
  const exact = easingBezier(e)
  if (exact) return { bezier: exact, exact: true }
  return { bezier: (typeof e === 'string' && PENNER_BEZIERS[e]) || [1 / 3, 1 / 3, 2 / 3, 2 / 3], exact: false }
}

const EASE_SET = new Set(EASINGS)

export function comboEasing (combo: string, custom: string | undefined): Easing | null {
  if (custom?.trim()) {
    try { return parseEasing(custom) } catch { return null }
  }
  return EASE_SET.has(combo) ? combo : combo === 'curve' ? 'linear' : null
}

export function writeCombo (e: Easing, options: string[]): { combo?: string; custom: string } {
  if (typeof e === 'string' && options.includes(e)) return { combo: e, custom: '' }
  return { custom: formatEasing(e) ?? '' }
}

export function isEasingName (name: string): boolean {
  return EASE_SET.has(name)
}
