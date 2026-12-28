import { parseColor, type RGBA, toHex } from './values'

export interface HSVA { h: number; s: number; v: number; a: number }

export function rgbaToHsva ([r, g, b, a]: RGBA): HSVA {
  const R = r / 255, G = g / 255, B = b / 255
  const max = Math.max(R, G, B), d = max - Math.min(R, G, B)
  let h = 0
  if (d) h = max === R ? ((G - B) / d) % 6 : max === G ? (B - R) / d + 2 : (R - G) / d + 4
  return { h: (h * 60 + 360) % 360, s: max ? (d / max) * 100 : 0, v: max * 100, a }
}

export function hsvaToRgba ({ h, s, v, a }: HSVA): RGBA {
  const S = s / 100, V = v / 100
  const f = (n: number) => {
    const k = (n + h / 60) % 6
    return 255 * (V - V * S * Math.max(0, Math.min(k, 4 - k, 1)))
  }
  return [f(5), f(3), f(1), a]
}

export function colorToHsva (text: string, previous?: HSVA): HSVA {
  const c = parseColor(text)
  if (!c) return previous ?? { h: 0, s: 0, v: 0, a: 1 }
  const next = rgbaToHsva(c)
  if (previous && (next.s === 0 || next.v === 0)) next.h = previous.h
  if (previous && next.v === 0) next.s = previous.s
  return next
}

export function hsvaToText (c: HSVA): string {
  return toHex(hsvaToRgba(c))
}

export function opaqueHex (c: HSVA): string {
  return toHex(hsvaToRgba({ ...c, a: 1 }), false)
}
