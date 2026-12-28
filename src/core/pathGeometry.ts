import { type Easing, easingFn } from './easing'
import { type Anchor, type Contour, isStraight, type Pt } from './path'

export interface Segment { c: number; k: number; a: Anchor; b: Anchor }

export function segmentsOf (contours: Contour[]): Segment[] {
  const out: Segment[] = []
  contours.forEach((ct, c) => {
    const an = ct.anchors
    for (let k = 0; k + 1 < an.length; k++) out.push({ c, k, a: an[k], b: an[k + 1] })
    if (ct.closed && an.length > 1) out.push({ c, k: an.length - 1, a: an[an.length - 1], b: an[0] })
  })
  return out
}

export function cubicAt (s: Segment, t: number): Pt {
  const u = 1 - t
  const w0 = u * u * u, w1 = 3 * u * u * t, w2 = 3 * u * t * t, w3 = t * t * t
  return [w0 * s.a.p[0] + w1 * s.a.o[0] + w2 * s.b.i[0] + w3 * s.b.p[0], w0 * s.a.p[1] + w1 * s.a.o[1] + w2 * s.b.i[1] + w3 * s.b.p[1]]
}

const lerp = (a: Pt, b: Pt, t: number): Pt => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]

export function splitSegment (contours: Contour[], c: number, k: number, t: number): number {
  const an = contours[c].anchors
  const a = an[k], b = an[(k + 1) % an.length]
  let m: Anchor
  if (isStraight(a, b)) {
    const p = lerp(a.p, b.p, t)
    m = { p, i: [...p] as Pt, o: [...p] as Pt, smooth: false }
  } else {
    const p01 = lerp(a.p, a.o, t), p12 = lerp(a.o, b.i, t), p23 = lerp(b.i, b.p, t)
    const p012 = lerp(p01, p12, t), p123 = lerp(p12, p23, t)
    m = { p: lerp(p012, p123, t), i: p012, o: p123, smooth: true }
    a.o = p01
    b.i = p23
  }
  an.splice(k + 1, 0, m)
  return k + 1
}

export function nearestOnPath (contours: Contour[], q: Pt, toPx: (p: Pt) => Pt, steps = 48): { c: number; k: number; t: number; dist: number; p: Pt } | null {
  let best: { c: number; k: number; t: number; dist: number; p: Pt } | null = null
  const Q = toPx(q)
  for (const s of segmentsOf(contours)) {
    for (let j = 0; j <= steps; j++) {
      const t = j / steps, p = cubicAt(s, t), P = toPx(p)
      const d = Math.hypot(P[0] - Q[0], P[1] - Q[1])
      if (!best || d < best.dist) best = { c: s.c, k: s.k, t, dist: d, p }
    }
  }
  return best
}

export interface ArcTable { total: number; pts: Pt[]; cum: number[] }

export function arcTable (contours: Contour[], W: number, H: number, steps = 64): ArcTable {
  const pts: Pt[] = [], cum: number[] = []
  let total = 0
  const segs = segmentsOf(contours)
  let prevC = -1
  for (const s of segs) {
    for (let j = s.c === prevC ? 1 : 0; j <= steps; j++) {
      const p = cubicAt(s, j / steps), P: Pt = [p[0] * W, p[1] * H]
      if (pts.length && j > 0) total += Math.hypot(P[0] - pts[pts.length - 1][0], P[1] - pts[pts.length - 1][1])
      pts.push(P)
      cum.push(total)
    }
    prevC = s.c
  }
  if (!pts.length) for (const ct of contours) if (ct.anchors.length) { pts.push([ct.anchors[0].p[0] * W, ct.anchors[0].p[1] * H]); cum.push(0); break }
  return { total, pts, cum }
}

export function pointAtProgress (tab: ArcTable, q: number, W: number, H: number): Pt | null {
  if (!tab.pts.length) return null
  if (tab.total <= 0) return [tab.pts[0][0] / W, tab.pts[0][1] / H]
  const s = Math.min(Math.max(q, 0), 1) * tab.total
  let lo = 0, hi = tab.cum.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (tab.cum[mid] < s) lo = mid
    else hi = mid
  }
  while (hi < tab.cum.length - 1 && tab.cum[hi] === tab.cum[lo]) hi++
  const span = tab.cum[hi] - tab.cum[lo]
  const k = span > 0 ? (s - tab.cum[lo]) / span : 0
  const a = tab.pts[lo], b = tab.pts[hi]
  return [(a[0] + (b[0] - a[0]) * k) / W, (a[1] + (b[1] - a[1]) * k) / H]
}

export interface MotionTiming { start: number; duration: number; easing: Easing | null; offset: number; loop: boolean }

export function motionProgress (m: MotionTiming, time: number): number {
  const t = time - m.start
  let q = easingFn(m.easing)(m.duration > 0 ? Math.min(1, Math.max(0, t / m.duration)) : 1) + (m.offset || 0)
  q = m.loop ? q - Math.floor(q) : Math.min(1, Math.max(0, q))
  return q
}
