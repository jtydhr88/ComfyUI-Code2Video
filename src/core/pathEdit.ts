import { type Contour, contoursToPoints, formatPoints, parsePath, parsePoints, pointsToContours, type Pt, serializePath } from './path'
import { splitSegment } from './pathGeometry'
import type { HandleRef, Sel } from './pathView'

export interface PathValue { path: string; points: string; smooth: boolean; closed: boolean }

export type PathMode = 'points' | 'bezier'

export interface PathState { mode: PathMode; pts: Pt[]; smooth: boolean; closed: boolean; contours: Contour[]; sel: Sel | null }

export function loadState (v: PathValue, pointsMode: boolean): { state: PathState; error: string | null } {
  const state: PathState = { mode: pointsMode ? 'points' : 'bezier', pts: [], smooth: v.smooth, closed: v.closed, contours: [], sel: null }
  try {
    const pts = pointsMode ? parsePoints(v.points) : []
    if (pts.length) state.pts = pts
    else if ((v.path || '').trim()) {
      state.mode = 'bezier'
      state.contours = parsePath(v.path)
    }
    return { state, error: null }
  } catch (e) {
    return { state, error: (e as Error).message }
  }
}

export function stateValue (s: PathState): PathValue {
  if (s.mode === 'points') return { path: '', points: formatPoints(s.pts), smooth: s.smooth, closed: s.closed }
  return { path: serializePath(s.contours), points: '', smooth: s.smooth, closed: s.closed }
}

export function shapeOf (s: PathState): Contour[] {
  return s.mode === 'points' ? pointsToContours(s.pts, s.smooth, s.closed) : s.contours
}

export function addPoint (s: PathState, q: Pt): Sel {
  if (s.mode === 'points') {
    s.pts.push([q[0], q[1]])
    s.sel = { c: 0, k: s.pts.length - 1 }
    return s.sel
  }
  let c = s.sel && s.contours[s.sel.c] ? s.sel.c : s.contours.length - 1
  if (c < 0) { s.contours.push({ anchors: [], closed: false }); c = 0 }
  const an = s.contours[c].anchors
  an.push({ p: [q[0], q[1]], i: [q[0], q[1]], o: [q[0], q[1]], smooth: false })
  s.sel = { c, k: an.length - 1 }
  return s.sel
}

export function insertOnSegment (s: PathState, c: number, k: number, t: number, p: Pt): Sel {
  if (s.mode === 'points') {
    s.pts.splice(k + 1, 0, [p[0], p[1]])
    s.sel = { c: 0, k: k + 1 }
  } else s.sel = { c, k: splitSegment(s.contours, c, k, t) }
  return s.sel
}

export function anchorPos (s: PathState, sel: Sel): Pt | null {
  return s.mode === 'points' ? s.pts[sel.k] ?? null : s.contours[sel.c]?.anchors[sel.k]?.p ?? null
}

export function moveAnchor (s: PathState, sel: Sel, q: Pt): void {
  if (s.mode === 'points') {
    if (s.pts[sel.k]) s.pts[sel.k] = [q[0], q[1]]
    return
  }
  const a = s.contours[sel.c]?.anchors[sel.k]
  if (!a) return
  const dx = q[0] - a.p[0], dy = q[1] - a.p[1]
  a.p = [q[0], q[1]]
  a.i = [a.i[0] + dx, a.i[1] + dy]
  a.o = [a.o[0] + dx, a.o[1] + dy]
}

export function moveHandle (s: PathState, h: HandleRef, q: Pt, breakSmooth = false): void {
  const a = s.contours[h.c]?.anchors[h.k]
  if (!a) return
  a[h.which] = [q[0], q[1]]
  if (breakSmooth) a.smooth = false
  if (!a.smooth) return
  const other = h.which === 'i' ? 'o' : 'i'
  const vx = q[0] - a.p[0], vy = q[1] - a.p[1], lv = Math.hypot(vx, vy)
  const lo = Math.hypot(a[other][0] - a.p[0], a[other][1] - a.p[1]) || lv
  if (lv > 1e-9) a[other] = [a.p[0] - vx / lv * lo, a.p[1] - vy / lv * lo]
}

export function pullHandles (s: PathState, sel: Sel, q: Pt): void {
  const a = s.contours[sel.c]?.anchors[sel.k]
  if (!a) return
  a.o = [q[0], q[1]]
  a.i = [2 * a.p[0] - q[0], 2 * a.p[1] - q[1]]
  a.smooth = true
}

export function removeSel (s: PathState): void {
  const sel = s.sel
  if (!sel) return
  if (s.mode === 'points') {
    s.pts.splice(sel.k, 1)
    s.sel = s.pts.length ? { c: 0, k: Math.max(0, sel.k - 1) } : null
    return
  }
  const ct = s.contours[sel.c]
  if (!ct) return
  ct.anchors.splice(sel.k, 1)
  if (!ct.anchors.length) {
    s.contours.splice(sel.c, 1)
    s.sel = null
  } else s.sel = { c: sel.c, k: Math.max(0, sel.k - 1) }
}

export function toggleSmooth (s: PathState, sel: Sel): void {
  const ct = s.contours[sel.c], a = ct?.anchors[sel.k]
  if (!a) return
  if (a.smooth) {
    a.i = [a.p[0], a.p[1]]
    a.o = [a.p[0], a.p[1]]
    a.smooth = false
    return
  }
  const n = ct.anchors.length
  const prev = sel.k > 0 || ct.closed ? ct.anchors[(sel.k - 1 + n) % n].p : a.p
  const next = sel.k < n - 1 || ct.closed ? ct.anchors[(sel.k + 1) % n].p : a.p
  let dx = next[0] - prev[0], dy = next[1] - prev[1]
  const l = Math.hypot(dx, dy)
  if (l < 1e-9) { dx = 1; dy = 0 } else { dx /= l; dy /= l }
  const li = Math.hypot(a.p[0] - prev[0], a.p[1] - prev[1]) / 3 || 0.05
  const lo = Math.hypot(next[0] - a.p[0], next[1] - a.p[1]) / 3 || 0.05
  a.i = [a.p[0] - dx * li, a.p[1] - dy * li]
  a.o = [a.p[0] + dx * lo, a.p[1] + dy * lo]
  a.smooth = true
}

export function setMode (s: PathState, m: PathMode): void {
  if (m === s.mode) return
  if (m === 'bezier') s.contours = pointsToContours(s.pts, s.smooth, s.closed)
  else {
    s.pts = contoursToPoints(s.contours)
    if (s.contours.length) s.closed = s.contours[0].closed
  }
  s.mode = m
  s.sel = null
}

export function setClosed (s: PathState, closed: boolean): void {
  if (s.mode === 'points') { s.closed = closed; return }
  const ct = s.contours[s.sel?.c ?? 0]
  if (ct) ct.closed = closed
}

export function isClosed (s: PathState): boolean {
  return s.mode === 'points' ? s.closed : !!s.contours[s.sel?.c ?? 0]?.closed
}
