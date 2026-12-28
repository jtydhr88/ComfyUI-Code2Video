import { type AudioBar, type Bar, rulerTicks, type TimelineModel } from '../../core/timeline'
import { RULER, type Row, type TimelineMarker, type View } from '../../core/timelineView'
import { type Envelope, envelopeAt, envelopeSpan } from '../../core/waveform'
import { type CanvasTheme, kindColor } from './colors'
import type { Thumbs } from './useMedia'

export interface TimelineScene {
  model: TimelineModel | null
  rows: Row[]
  view: View
  top: number
  scrollY: number
  time: number
  selected: ReadonlySet<string>
  solo: string | null
  range: [number, number] | null
  markers: TimelineMarker[]
  guide: number | null
  hoverBar: Bar | null
  box: { x0: number; y0: number; x1: number; y1: number } | null
  mix: Envelope | null
  tracks: (Envelope | null)[]
  thumbs: Thumbs | null
}

function roundRect (c: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h / 2)
  c.beginPath()
  c.moveTo(x + rr, y)
  c.arcTo(x + w, y, x + w, y + h, rr)
  c.arcTo(x + w, y + h, x, y + h, rr)
  c.arcTo(x, y + h, x, y, rr)
  c.arcTo(x, y, x + w, y, rr)
  c.closePath()
}

export function drawTimeline (c: CanvasRenderingContext2D, w: number, h: number, s: TimelineScene, th: CanvasTheme) {
  const pps = w / Math.max(1e-6, s.view.t1 - s.view.t0)
  const X = (t: number) => (t - s.view.t0) * pps
  const T = (x: number) => s.view.t0 + x / pps
  c.fillStyle = th.panel
  c.fillRect(0, 0, w, h)
  const m = s.model
  if (!m || w < 10) return
  const ticks = rulerTicks(s.view.t0, s.view.t1, pps, m.fps, 80)
  const top = s.top
  c.save()
  c.beginPath(); c.rect(0, top, w, h - top); c.clip()
  s.rows.forEach((r, i) => {
    const y = top + r.y - s.scrollY
    if (y + r.h < top || y > h) return
    if (i % 2 === 0) { c.fillStyle = th.bg; c.globalAlpha = 0.35; c.fillRect(0, y, w, r.h) }
    if (r.bar && s.selected.has(r.bar.path)) { c.fillStyle = th.accent; c.globalAlpha = 0.08; c.fillRect(0, y, w, r.h) }
    c.globalAlpha = 1
  })
  c.strokeStyle = th.border
  c.globalAlpha = 0.5
  for (const tk of ticks) if (tk.major) {
    const x = Math.round(X(tk.t)) + 0.5
    c.beginPath(); c.moveTo(x, top); c.lineTo(x, h); c.stroke()
  }
  c.globalAlpha = 0.5
  c.fillStyle = th.stage
  const xe = X(m.duration), x0 = X(0)
  if (xe < w) c.fillRect(Math.max(0, xe), top, w - xe, h - top)
  if (x0 > 0) c.fillRect(0, top, x0, h - top)
  c.globalAlpha = 1
  for (const mk of s.markers) {
    const x = Math.round(X(mk.t)) + 0.5
    c.strokeStyle = mk.kind === 'beat' ? th.dim : th.accent
    c.globalAlpha = mk.kind === 'beat' ? 0.25 : 0.5
    c.setLineDash(mk.kind === 'beat' ? [2, 3] : [])
    c.beginPath(); c.moveTo(x, top); c.lineTo(x, h); c.stroke()
    c.setLineDash([]); c.globalAlpha = 1
  }
  for (const r of s.rows) {
    const y = top + r.y - s.scrollY
    if (y + r.h < top || y > h) continue
    if (r.bar) drawBar(c, X, r.bar, y, r.h, s, th)
    else if (r.audio) drawAudioBar(c, X, T, w, r.audio, s.tracks[r.audio.index] ?? null, y, r.h, th)
    else if (r.type === 'mix') drawMix(c, X, T, w, y, r.h, m, s.mix, th)
  }
  if (s.box) {
    const bx = Math.min(s.box.x0, s.box.x1), by = Math.min(s.box.y0, s.box.y1)
    const bw = Math.abs(s.box.x1 - s.box.x0), bh = Math.abs(s.box.y1 - s.box.y0)
    c.fillStyle = th.accent; c.globalAlpha = 0.12; c.fillRect(bx, by, bw, bh)
    c.globalAlpha = 1; c.strokeStyle = th.accent; c.strokeRect(bx + 0.5, by + 0.5, bw, bh)
  }
  c.restore()
  c.fillStyle = th.panel
  c.fillRect(0, 0, w, top)
  if (s.thumbs) drawThumbs(c, X, w, top - RULER, s.thumbs, m, th)
  if (s.range) {
    const a = X(s.range[0]), b = X(s.range[1])
    c.fillStyle = th.accent; c.globalAlpha = 0.22
    c.fillRect(a, 0, b - a, RULER)
    c.globalAlpha = 1
    c.fillRect(a, RULER - 3, b - a, 3)
  }
  c.font = '10px ui-monospace, monospace'
  c.textBaseline = 'middle'
  for (const tk of ticks) {
    const x = Math.round(X(tk.t)) + 0.5
    c.strokeStyle = th.dim
    c.globalAlpha = tk.major ? 0.8 : 0.35
    c.beginPath(); c.moveTo(x, tk.major ? 9 : RULER - 6); c.lineTo(x, RULER); c.stroke()
    c.globalAlpha = 1
    if (tk.label) { c.fillStyle = th.dim; c.fillText(tk.label, x + 3, 8) }
  }
  for (const mk of s.markers) {
    if (mk.kind === 'beat') continue
    const x = X(mk.t)
    c.fillStyle = th.accent
    c.beginPath(); c.moveTo(x - 4, RULER - 8); c.lineTo(x + 4, RULER - 8); c.lineTo(x, RULER - 2); c.closePath(); c.fill()
  }
  c.strokeStyle = th.border
  c.beginPath(); c.moveTo(0, top - 0.5); c.lineTo(w, top - 0.5); c.stroke()
  if (s.guide !== null) {
    const x = Math.round(X(s.guide)) + 0.5
    c.strokeStyle = th.accent
    c.setLineDash([4, 3])
    c.beginPath(); c.moveTo(x, 0); c.lineTo(x, h); c.stroke()
    c.setLineDash([])
  }
  const px = Math.round(X(s.time)) + 0.5
  if (px >= -8 && px <= w + 8) {
    c.strokeStyle = th.playhead; c.lineWidth = 1.5
    c.beginPath(); c.moveTo(px, 4); c.lineTo(px, h); c.stroke()
    c.lineWidth = 1
    c.fillStyle = th.playhead
    c.beginPath(); c.moveTo(px - 6, 0); c.lineTo(px + 6, 0); c.lineTo(px + 6, 8); c.lineTo(px, 14); c.lineTo(px - 6, 8); c.closePath(); c.fill()
  }
}

function drawThumbs (c: CanvasRenderingContext2D, X: (t: number) => number, w: number, hh: number, t: Thumbs, m: TimelineModel, th: CanvasTheme) {
  c.fillStyle = th.stage
  c.fillRect(0, RULER, w, hh)
  const n = t.times.length
  for (let i = 0; i < n; i++) {
    const a = X(t.times[i]), b = i + 1 < n ? X(t.times[i + 1]) : X(m.duration)
    if (b < 0 || a > w) continue
    const dw = Math.max(1, b - a)
    const sw = Math.min(t.w, (dw / hh) * t.h)
    c.drawImage(t.img, i * t.w, 0, sw, t.h, a, RULER + 1, Math.min(dw, (sw / t.h) * (hh - 2)), hh - 2)
  }
}

function drawBar (c: CanvasRenderingContext2D, X: (t: number) => number, b: Bar, y: number, h: number, s: TimelineScene, th: CanvasTheme) {
  const x0 = X(b.start), x1 = X(b.end)
  const pad = 3
  const sel = s.selected.has(b.path)
  const bx = Math.round(x0) + 0.5, bw = Math.max(2, Math.round(x1 - x0) - 1)
  c.globalAlpha = s.solo !== null && b.path.split('/')[0] !== s.solo ? 0.35 : 1
  roundRect(c, bx, y + pad, bw, h - pad * 2, 4)
  c.fillStyle = kindColor(b.kind, th.light, b.locked ? 0.35 : 0.62)
  c.fill()
  if (b.autoEnd) {
    const gx = Math.max(bx, x1 - 18)
    const g = c.createLinearGradient(gx, 0, x1, 0)
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,0.25)')
    c.fillStyle = g
    c.fillRect(gx, y + pad, x1 - gx, h - pad * 2)
  }
  c.lineWidth = sel ? 2 : 1
  c.strokeStyle = sel ? th.fg : kindColor(b.kind, th.light, 1)
  if (b.derived && !b.locked) c.setLineDash([4, 2])
  roundRect(c, bx, y + pad, bw, h - pad * 2, 4)
  c.stroke()
  c.setLineDash([])
  c.lineWidth = 1
  if (bw > 24) {
    c.save()
    c.beginPath(); c.rect(bx + 6, y, bw - 12, h); c.clip()
    c.fillStyle = th.light ? '#111' : '#fff'
    c.font = '11px ui-sans-serif, system-ui, sans-serif'
    c.textBaseline = 'middle'
    c.fillText(b.label, Math.max(bx + 6, 6), y + h / 2 + 0.5)
    c.restore()
  }
  if (!b.locked && bw > 14 && (sel || s.hoverBar === b)) {
    c.fillStyle = th.fg
    c.globalAlpha = 0.7
    if (b.canTrimStart) c.fillRect(bx + 2, y + h / 2 - 5, 2, 10)
    if (b.canTrimEnd) c.fillRect(bx + bw - 4, y + h / 2 - 5, 2, 10)
  }
  c.globalAlpha = 1
}

function drawWave (c: CanvasRenderingContext2D, X: (t: number) => number, T: (x: number) => number, xa: number, xb: number, origin: number, mid: number, amp: number, env: Envelope) {
  const end = Math.min(xb, X(origin + envelopeSpan(env)))
  for (let x = Math.max(0, Math.floor(xa)); x < end; x++) {
    const [mn, mx] = envelopeAt(env, T(x) - origin, T(x + 1) - origin)
    c.fillRect(x, mid - mx * amp, 1, Math.max(1, (mx - mn) * amp))
  }
}

function drawAudioBar (c: CanvasRenderingContext2D, X: (t: number) => number, T: (x: number) => number, w: number, a: AudioBar, env: Envelope | null, y: number, h: number, th: CanvasTheme) {
  const x0 = X(a.start), x1 = X(a.end)
  roundRect(c, x0 + 0.5, y + 3, Math.max(2, x1 - x0 - 1), h - 6, 4)
  c.fillStyle = kindColor('audio', th.light, a.canMove ? 0.35 : 0.2)
  c.fill()
  c.strokeStyle = kindColor('audio', th.light, 1)
  c.stroke()
  if (!env) return
  c.save()
  c.beginPath(); c.rect(x0, y + 3, x1 - x0, h - 6); c.clip()
  c.fillStyle = kindColor('audio', th.light, 0.9)
  drawWave(c, X, T, Math.max(0, x0), Math.min(w, x1), a.start, y + h / 2, (h - 10) / 2, env)
  c.restore()
}

function drawMix (c: CanvasRenderingContext2D, X: (t: number) => number, T: (x: number) => number, w: number, y: number, h: number, m: TimelineModel, env: Envelope | null, th: CanvasTheme) {
  const mid = y + h / 2
  c.strokeStyle = th.border
  c.globalAlpha = 0.6
  c.beginPath(); c.moveTo(Math.max(0, X(0)), mid + 0.5); c.lineTo(Math.min(w, X(m.duration)), mid + 0.5); c.stroke()
  c.globalAlpha = 1
  if (!env) return
  c.fillStyle = kindColor('audio', th.light, 0.85)
  drawWave(c, X, T, Math.max(0, X(0)), w, 0, mid, (h - 6) / 2, env)
}
