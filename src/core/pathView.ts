import type { Contour, Pt } from './path'
import { segmentsOf } from './pathGeometry'

export interface View { ox: number; oy: number; sw: number; sh: number }

export interface Sel { c: number; k: number }

export interface HandleRef { c: number; k: number; which: 'i' | 'o' }

export function fitView (w: number, h: number, aspect: number, margin = 22): View {
  const aw = Math.max(1, w - 2 * margin), ah = Math.max(1, h - 2 * margin)
  let sw = aw, sh = aw / aspect
  if (sh > ah) { sh = ah; sw = ah * aspect }
  return { ox: (w - sw) / 2, oy: (h - sh) / 2, sw, sh }
}

export const toPx = (v: View, p: Pt): Pt => [v.ox + p[0] * v.sw, v.oy + p[1] * v.sh]

export const fromPx = (v: View, P: Pt): Pt => [(P[0] - v.ox) / v.sw, (P[1] - v.oy) / v.sh]

export function svgPathPx (contours: Contour[], v: View): string {
  const f = (p: Pt) => toPx(v, p).map((n) => n.toFixed(2)).join(' ')
  return segmentsOf(contours).map((s) => `M${f(s.a.p)}C${f(s.a.o)} ${f(s.b.i)} ${f(s.b.p)}`).join('')
}

export function visibleHandles (contours: Contour[], sel: Sel | null): HandleRef[] {
  const ct = sel ? contours[sel.c] : null
  if (!sel || !ct || !ct.anchors[sel.k]) return []
  const n = ct.anchors.length, k = sel.k
  const out: HandleRef[] = [{ c: sel.c, k, which: 'i' }, { c: sel.c, k, which: 'o' }]
  if (k > 0 || ct.closed) out.push({ c: sel.c, k: (k - 1 + n) % n, which: 'o' })
  if (k < n - 1 || ct.closed) out.push({ c: sel.c, k: (k + 1) % n, which: 'i' })
  return out.filter((h) => {
    const a = ct.anchors[h.k], q = a[h.which]
    if (Math.abs(q[0] - a.p[0]) < 1e-9 && Math.abs(q[1] - a.p[1]) < 1e-9) return false
    return ct.closed || !((h.which === 'i' && h.k === 0) || (h.which === 'o' && h.k === n - 1))
  })
}
