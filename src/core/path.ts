export type Pt = [number, number]

export interface Anchor { p: Pt; i: Pt; o: Pt; smooth: boolean }

export interface Contour { anchors: Anchor[]; closed: boolean }

const TOKENS = /[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g

const CMD = /^[MmLlHhVvCcSsQqTtAaZz]$/

const same = (a: Pt, b: Pt, eps = 1e-9) => Math.abs(a[0] - b[0]) <= eps && Math.abs(a[1] - b[1]) <= eps

export function anchorAt (p: Pt): Anchor {
  return { p: [p[0], p[1]], i: [p[0], p[1]], o: [p[0], p[1]], smooth: false }
}

function arcCubics (x0: number, y0: number, rx: number, ry: number, phiDeg: number, large: boolean, sweep: boolean, x: number, y: number): [Pt, Pt, Pt][] {
  if (same([x0, y0], [x, y])) return []
  rx = Math.abs(rx)
  ry = Math.abs(ry)
  if (!rx || !ry) return [[[x0, y0], [x, y], [x, y]]]
  const phi = phiDeg * Math.PI / 180, cs = Math.cos(phi), sn = Math.sin(phi)
  const dx = (x0 - x) / 2, dy = (y0 - y) / 2
  const x1 = cs * dx + sn * dy, y1 = -sn * dx + cs * dy
  const lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
  if (lam > 1) { rx *= Math.sqrt(lam); ry *= Math.sqrt(lam) }
  const num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
  const den = rx * rx * y1 * y1 + ry * ry * x1 * x1
  let k = Math.sqrt(Math.max(0, num / den))
  if (large === sweep) k = -k
  const cxp = k * rx * y1 / ry, cyp = -k * ry * x1 / rx
  const cx = cs * cxp - sn * cyp + (x0 + x) / 2, cy = sn * cxp + cs * cyp + (y0 + y) / 2
  const ang = (ux: number, uy: number, vx: number, vy: number) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
  const t1 = ang(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry)
  let dt = ang((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry)
  if (!sweep && dt > 0) dt -= 2 * Math.PI
  if (sweep && dt < 0) dt += 2 * Math.PI
  const n = Math.max(1, Math.ceil(Math.abs(dt) / (Math.PI / 2) - 1e-9))
  const step = dt / n, a = 4 / 3 * Math.tan(step / 4)
  const at = (t: number): Pt => [cx + rx * Math.cos(t) * cs - ry * Math.sin(t) * sn, cy + rx * Math.cos(t) * sn + ry * Math.sin(t) * cs]
  const d = (t: number): Pt => [-rx * Math.sin(t) * cs - ry * Math.cos(t) * sn, -rx * Math.sin(t) * sn + ry * Math.cos(t) * cs]
  const out: [Pt, Pt, Pt][] = []
  for (let s = 0; s < n; s++) {
    const ta = t1 + s * step, tb = ta + step
    const pa = at(ta), pb = s === n - 1 ? [x, y] as Pt : at(tb), da = d(ta), db = d(tb)
    out.push([[pa[0] + a * da[0], pa[1] + a * da[1]], [pb[0] - a * db[0], pb[1] - a * db[1]], pb])
  }
  return out
}

export function markSmooth (contours: Contour[]): Contour[] {
  for (const c of contours) {
    for (const a of c.anchors) {
      const ux = a.p[0] - a.i[0], uy = a.p[1] - a.i[1], vx = a.o[0] - a.p[0], vy = a.o[1] - a.p[1]
      const lu = Math.hypot(ux, uy), lv = Math.hypot(vx, vy)
      a.smooth = lu > 1e-9 && lv > 1e-9 && Math.abs(ux * vy - uy * vx) <= 1e-3 * lu * lv && ux * vx + uy * vy > 0
    }
  }
  return contours
}

export function parsePath (d: string, sx = 1, sy = 1): Contour[] {
  const toks = (d || '').match(TOKENS) ?? []
  const out: Contour[] = []
  let cur: Contour | null = null
  let i = 0, cmd: string | null = null
  let x = 0, y = 0, mx = 0, my = 0
  let lastC: Pt | null = null, lastQ: Pt | null = null
  const nums = (k: number) => {
    if (i + k > toks.length || toks.slice(i, i + k).some((t) => CMD.test(t))) throw new Error(`path: ${cmd} needs ${k} numbers`)
    const v = toks.slice(i, i + k).map(Number)
    i += k
    return v
  }
  const start = (p: Pt) => { cur = { anchors: [anchorAt(p)], closed: false }; out.push(cur) }
  const cubic = (c1: Pt, c2: Pt, p: Pt) => {
    if (!cur) start([x, y])
    const an = cur!.anchors
    an[an.length - 1].o = c1
    an.push({ p, i: c2, o: [p[0], p[1]], smooth: false })
    x = p[0]
    y = p[1]
  }
  const line = (p: Pt) => cubic([x, y], [p[0], p[1]], p)
  while (i < toks.length) {
    if (CMD.test(toks[i])) {
      cmd = toks[i++]
      if (cmd === 'Z' || cmd === 'z') {
        if (cur) {
          const c: Contour = cur
          const an = c.anchors
          if (an.length > 1 && same(an[an.length - 1].p, an[0].p)) an[0].i = an.pop()!.i
          c.closed = true
        }
        cur = null
        x = mx
        y = my
        lastC = lastQ = null
        continue
      }
    }
    if (cmd === null) throw new Error('path: data does not start with a command')
    const rel: boolean = cmd === cmd.toLowerCase()
    const c = cmd.toUpperCase()
    const ox = rel ? x : 0, oy = rel ? y : 0
    if (c === 'M') {
      const v = nums(2)
      x = v[0] + ox
      y = v[1] + oy
      start([x, y])
      mx = x
      my = y
      cmd = rel ? 'l' : 'L'
    } else if (c === 'L') {
      const v = nums(2)
      line([v[0] + ox, v[1] + oy])
    } else if (c === 'H') {
      line([nums(1)[0] + (rel ? x : 0), y])
    } else if (c === 'V') {
      line([x, nums(1)[0] + (rel ? y : 0)])
    } else if (c === 'C') {
      const v = nums(6)
      cubic([v[0] + ox, v[1] + oy], [v[2] + ox, v[3] + oy], [v[4] + ox, v[5] + oy])
      lastC = [v[2] + ox, v[3] + oy]
    } else if (c === 'S') {
      const v = nums(4)
      const c1: Pt = lastC ? [2 * x - lastC[0], 2 * y - lastC[1]] : [x, y]
      cubic(c1, [v[0] + ox, v[1] + oy], [v[2] + ox, v[3] + oy])
      lastC = [v[0] + ox, v[1] + oy]
    } else if (c === 'Q' || c === 'T') {
      const v = nums(c === 'Q' ? 4 : 2)
      const q: Pt = c === 'Q' ? [v[0] + ox, v[1] + oy] : lastQ ? [2 * x - lastQ[0], 2 * y - lastQ[1]] : [x, y]
      const p: Pt = c === 'Q' ? [v[2] + ox, v[3] + oy] : [v[0] + ox, v[1] + oy]
      cubic([x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)], [p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1])], p)
      lastQ = q
    } else if (c === 'A') {
      const v = nums(7)
      const ex = v[5] + ox, ey = v[6] + oy
      const segs = arcCubics(x * sx, y * sy, v[0] * sx, v[1] * sy, v[2], !!v[3], !!v[4], ex * sx, ey * sy)
      if (!segs.length) line([ex, ey])
      for (const [c1, c2, p] of segs) cubic([c1[0] / sx, c1[1] / sy], [c2[0] / sx, c2[1] / sy], [p[0] / sx, p[1] / sy])
      x = ex
      y = ey
    }
    if (c !== 'C' && c !== 'S') lastC = null
    if (c !== 'Q' && c !== 'T') lastQ = null
  }
  return markSmooth(out)
}

export function fmtCoord (v: number, digits = 4): string {
  const r = +v.toFixed(digits)
  return String(Object.is(r, -0) ? 0 : r)
}

const xy = (p: Pt, digits: number) => `${fmtCoord(p[0], digits)} ${fmtCoord(p[1], digits)}`

export function isStraight (a: Anchor, b: Anchor): boolean {
  return same(a.o, a.p) && same(b.i, b.p)
}

export function serializePath (contours: Contour[], digits = 4): string {
  const parts: string[] = []
  const seg = (a: Anchor, b: Anchor) => isStraight(a, b) ? `L ${xy(b.p, digits)}` : `C ${xy(a.o, digits)}, ${xy(b.i, digits)}, ${xy(b.p, digits)}`
  for (const c of contours) {
    const an = c.anchors
    if (!an.length) continue
    parts.push(`M ${xy(an[0].p, digits)}`)
    for (let k = 1; k < an.length; k++) parts.push(seg(an[k - 1], an[k]))
    if (c.closed) {
      if (an.length > 1 && !isStraight(an[an.length - 1], an[0])) parts.push(seg(an[an.length - 1], an[0]))
      parts.push('Z')
    }
  }
  return parts.join(' ')
}

export function parsePoints (text: string): Pt[] {
  const t = (text || '').trim()
  if (!t) return []
  let v: unknown
  try { v = JSON.parse(t) } catch { throw new Error('points: not JSON, expected [[x, y], ...]') }
  if (!Array.isArray(v) || !v.every((p) => Array.isArray(p) && p.length >= 2 && p.slice(0, 2).every((n) => typeof n === 'number' && Number.isFinite(n)))) {
    throw new Error('points: expected [[x, y], ...]')
  }
  return (v as number[][]).map((p) => [p[0], p[1]])
}

export function formatPoints (pts: Pt[], digits = 4): string {
  return pts.length ? `[${pts.map((p) => `[${fmtCoord(p[0], digits)}, ${fmtCoord(p[1], digits)}]`).join(', ')}]` : ''
}

export function pointsToContours (pts: Pt[], smooth: boolean, closed: boolean): Contour[] {
  const n = pts.length
  if (!n) return []
  const an = pts.map(anchorAt)
  if (smooth && n >= 3) {
    const at = (i: number) => closed ? pts[(i + n) % n] : pts[Math.min(Math.max(i, 0), n - 1)]
    for (let i = 0; i < (closed ? n : n - 1); i++) {
      const p0 = at(i - 1), p1 = at(i), p2 = at(i + 1), p3 = at(i + 2)
      an[i].o = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6]
      an[(i + 1) % n].i = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6]
    }
  }
  return markSmooth([{ anchors: an, closed }])
}

export function contoursToPoints (contours: Contour[]): Pt[] {
  return contours.flatMap((c) => c.anchors.map((a) => [a.p[0], a.p[1]] as Pt))
}

export function cloneContours (contours: Contour[]): Contour[] {
  return contours.map((c) => ({ closed: c.closed, anchors: c.anchors.map((a) => ({ p: [...a.p] as Pt, i: [...a.i] as Pt, o: [...a.o] as Pt, smooth: a.smooth })) }))
}

export function mapContours (contours: Contour[], f: (p: Pt) => Pt): Contour[] {
  return contours.map((c) => ({ closed: c.closed, anchors: c.anchors.map((a) => ({ p: f(a.p), i: f(a.i), o: f(a.o), smooth: a.smooth })) }))
}

export interface SvgSnippet { d: string; box: [number, number, number, number] | null }

export function parseSvgSnippet (text: string): SvgSnippet {
  const t = (text || '').trim()
  if (!t.includes('<')) return { d: t, box: null }
  const ds = [...t.matchAll(/<path\b[^>]*?\sd\s*=\s*(["'])([\s\S]*?)\1/gi)].map((m) => m[2])
  const vb = t.match(/viewBox\s*=\s*(["'])([^"']*)\1/i)
  let box: SvgSnippet['box'] = null
  if (vb) {
    const n = vb[2].trim().split(/[\s,]+/).map(Number)
    if (n.length === 4 && n.every(Number.isFinite) && n[2] > 0 && n[3] > 0) box = [n[0], n[1], n[2], n[3]]
  }
  if (!box) {
    const svg = t.match(/<svg\b[^>]*>/i)?.[0] ?? ''
    const w = parseFloat(svg.match(/\swidth\s*=\s*(["'])([\d.]+)/i)?.[2] ?? '')
    const h = parseFloat(svg.match(/\sheight\s*=\s*(["'])([\d.]+)/i)?.[2] ?? '')
    if (w > 0 && h > 0) box = [0, 0, w, h]
  }
  return { d: ds.join(' '), box }
}

export function importPixels (d: string, box: [number, number, number, number]): Contour[] {
  const [x0, y0, w, h] = box
  if (!(w > 0) || !(h > 0)) throw new Error('artboard width and height must be above 0')
  return markSmooth(mapContours(parsePath(d), (p) => [(p[0] - x0) / w, (p[1] - y0) / h]))
}
