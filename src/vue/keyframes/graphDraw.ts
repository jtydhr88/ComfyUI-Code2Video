import { isHold } from '../../core/easing'
import { comp, type GraphBox, type GraphView, handleBezier, handlePoints, mapper, niceStep, segEasing, segValue } from '../../core/keyGraph'
import type { Key } from '../../core/keyframes'
import { rulerTicks } from '../../core/timeline'
import type { Easing } from '../../core/easing'

export interface GraphPalette { fg: string; dim: string; border: string; bg: string; panel: string; accent: string; channels: string[] }
export interface GraphScene {
  keys: Key[]
  channels: number
  active: number
  visible: Set<number>
  selected: Set<number>
  def: Easing | null
  view: GraphView
  box: GraphBox
  fps: number
  beat?: (n: number) => string
  showHandles: (i: number) => boolean
  marquee: [number, number, number, number] | null
}

export function drawGraph (c: CanvasRenderingContext2D, s: GraphScene, p: GraphPalette): void {
  const { w, h, top } = s.box
  const m = mapper(s.view, s.box)
  c.fillStyle = p.panel
  c.fillRect(0, 0, w, h)
  c.font = '10px ui-monospace, monospace'
  c.textBaseline = 'middle'
  c.lineWidth = 1
  for (const tk of rulerTicks(s.view.x0, s.view.x1, w / (s.view.x1 - s.view.x0), s.fps, 70, s.beat)) {
    const x = Math.round(m.tx(tk.t)) + 0.5
    c.strokeStyle = p.border
    c.globalAlpha = tk.major ? 0.9 : 0.35
    c.beginPath(); c.moveTo(x, tk.major ? 0 : top - 5); c.lineTo(x, tk.major ? h : top); c.stroke()
    c.globalAlpha = 1
    if (tk.label) { c.fillStyle = p.dim; c.fillText(tk.label, x + 3, top / 2) }
  }
  const ystep = niceStep(((s.view.y1 - s.view.y0) * 40) / Math.max(1, h - top))
  for (let v = Math.ceil(s.view.y0 / ystep) * ystep; v <= s.view.y1; v += ystep) {
    const y = Math.round(m.vy(v)) + 0.5
    c.strokeStyle = p.border
    c.globalAlpha = Math.abs(v) < ystep / 2 ? 1 : 0.45
    c.beginPath(); c.moveTo(0, y); c.lineTo(w, y); c.stroke()
    c.globalAlpha = 1
    c.fillStyle = p.dim
    c.fillText(String(+v.toFixed(4)), 4, y - 7)
  }
  c.fillStyle = p.bg
  c.globalAlpha = 0.5
  c.fillRect(0, 0, w, top)
  c.globalAlpha = 1
  for (let ch = 0; ch < s.channels; ch++) if (s.visible.has(ch) && ch !== s.active) drawCurve(c, s, p, ch, 0.35)
  drawCurve(c, s, p, s.active, 1)
  drawHandles(c, s, p)
  s.keys.forEach((k, i) => {
    const x = m.tx(k.t), y = m.vy(comp(k, s.active, s.channels))
    const r = s.selected.has(i) ? 6 : 5
    c.fillStyle = s.selected.has(i) ? p.fg : p.channels[s.active]
    c.strokeStyle = p.bg
    c.lineWidth = 1.2
    c.beginPath(); c.moveTo(x, y - r); c.lineTo(x + r, y); c.lineTo(x, y + r); c.lineTo(x - r, y); c.closePath(); c.fill(); c.stroke()
    c.lineWidth = 1
  })
  if (s.marquee) {
    const [x0, y0, x1, y1] = s.marquee
    c.strokeStyle = p.accent
    c.fillStyle = p.accent
    c.globalAlpha = 0.12
    c.fillRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0))
    c.globalAlpha = 1
    c.strokeRect(Math.min(x0, x1) + 0.5, Math.min(y0, y1) + 0.5, Math.abs(x1 - x0), Math.abs(y1 - y0))
  }
}

function drawCurve (c: CanvasRenderingContext2D, s: GraphScene, p: GraphPalette, ch: number, alpha: number): void {
  const m = mapper(s.view, s.box)
  const ks = s.keys
  c.strokeStyle = p.channels[ch]
  c.globalAlpha = alpha
  c.lineWidth = alpha < 1 ? 1.4 : 2
  c.beginPath()
  c.moveTo(0, m.vy(comp(ks[0], ch, s.channels)))
  c.lineTo(m.tx(ks[0].t), m.vy(comp(ks[0], ch, s.channels)))
  for (let i = 0; i < ks.length - 1; i++) {
    const xa = m.tx(ks[i].t), xb = m.tx(ks[i + 1].t)
    if (isHold(segEasing(ks, i, s.def))) {
      c.lineTo(xb, m.vy(comp(ks[i], ch, s.channels)))
      c.lineTo(xb, m.vy(comp(ks[i + 1], ch, s.channels)))
      continue
    }
    const n = Math.max(2, Math.min(200, Math.ceil(xb - xa)))
    for (let j = 1; j <= n; j++) c.lineTo(xa + ((xb - xa) * j) / n, m.vy(segValue(ks, i, ch, j / n, s.channels, s.def)))
  }
  c.lineTo(s.box.w, m.vy(comp(ks[ks.length - 1], ch, s.channels)))
  c.stroke()
  c.globalAlpha = 1
  c.lineWidth = 1
}

function drawHandles (c: CanvasRenderingContext2D, s: GraphScene, p: GraphPalette): void {
  const m = mapper(s.view, s.box)
  for (let i = 0; i < s.keys.length - 1; i++) {
    if (!s.showHandles(i)) continue
    const hb = handleBezier(s.keys, i, s.def)
    if (!hb) continue
    const [t1, v1, t2, v2] = handlePoints(s.keys, i, s.active, s.channels, hb.bezier)
    const a = s.keys[i], b = s.keys[i + 1]
    c.strokeStyle = p.fg
    c.globalAlpha = 0.6
    c.setLineDash(hb.exact ? [] : [3, 3])
    c.beginPath()
    c.moveTo(m.tx(a.t), m.vy(comp(a, s.active, s.channels))); c.lineTo(m.tx(t1), m.vy(v1))
    c.moveTo(m.tx(b.t), m.vy(comp(b, s.active, s.channels))); c.lineTo(m.tx(t2), m.vy(v2))
    c.stroke()
    c.setLineDash([])
    c.globalAlpha = 1
    for (const [x, y] of [[m.tx(t1), m.vy(v1)], [m.tx(t2), m.vy(v2)]]) {
      c.beginPath(); c.arc(x, y, 4, 0, Math.PI * 2)
      if (hb.exact) { c.fillStyle = p.channels[s.active]; c.fill() } else { c.fillStyle = p.panel; c.fill(); c.strokeStyle = p.channels[s.active]; c.lineWidth = 1.5; c.stroke(); c.lineWidth = 1 }
    }
  }
}
