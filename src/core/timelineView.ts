import type { AudioBar, Bar, TimelineModel } from './timeline'
import type { ApiPrompt, InputEdit } from './types'

export const RULER = 24
export const ROW = 26
export const AUDIO_ROW = 34
export const THUMB_H = 40
export const EDGE = 6

export interface View { t0: number; t1: number }
export interface TimelineMarker { t: number; label?: string; kind?: 'marker' | 'beat' }
export interface Row { type: 'bar' | 'audio' | 'mix'; bar?: Bar; audio?: AudioBar; y: number; h: number }
export interface Hit { bar?: Bar; audio?: AudioBar; part: 'move' | 'start' | 'end' }

export function visibleBars (m: TimelineModel, collapsed: ReadonlySet<string>): Bar[] {
  const byParent = new Map<string | null, Bar[]>()
  for (const b of m.bars) {
    const list = byParent.get(b.parent) ?? []
    list.push(b)
    byParent.set(b.parent, list)
  }
  const out: Bar[] = []
  const walk = (parent: string | null) => {
    const kids = byParent.get(parent) ?? []
    for (let i = kids.length - 1; i >= 0; i--) {
      out.push(kids[i])
      if (kids[i].children.length && !collapsed.has(kids[i].path)) walk(kids[i].path)
    }
  }
  walk(null)
  return out
}

export function layoutRows (m: TimelineModel | null, collapsed: ReadonlySet<string>, mix: boolean): Row[] {
  const rows: Row[] = []
  if (!m) return rows
  let y = 0
  for (const b of visibleBars(m, collapsed)) { rows.push({ type: 'bar', bar: b, y, h: ROW }); y += ROW }
  if (m.hasAudio || mix) { rows.push({ type: 'mix', y, h: AUDIO_ROW }); y += AUDIO_ROW }
  for (const a of m.audio) { rows.push({ type: 'audio', audio: a, y, h: AUDIO_ROW }); y += AUDIO_ROW }
  return rows
}

export function rowsHeight (rows: Row[]): number {
  return rows.reduce((a, r) => Math.max(a, r.y + r.h), 0)
}

export function fitView (duration: number): View {
  const d = duration || 1
  return { t0: -d * 0.02, t1: d * 1.02 }
}

export function zoomView (v: View, t: number, f: number, fps: number, duration: number): View {
  const span = Math.min(Math.max((v.t1 - v.t0) * f, 16 / (fps || 30)), Math.max(10, (duration || 10) * 4))
  const k = (t - v.t0) / (v.t1 - v.t0)
  return { t0: t - k * span, t1: t - k * span + span }
}

export function followView (v: View, t: number): View {
  if (t >= v.t0 && t <= v.t1) return v
  const span = v.t1 - v.t0
  return { t0: t - span * 0.1, t1: t + span * 0.9 }
}

export function panView (v: View, dt: number): View {
  return { t0: v.t0 + dt, t1: v.t1 + dt }
}

export function hitTest (rows: Row[], timeX: (t: number) => number, top: number, scrollY: number, x: number, y: number): Hit | null {
  if (y < top) return null
  const ry = y - top + scrollY
  const r = rows.find((row) => ry >= row.y && ry < row.y + row.h)
  if (!r) return null
  if (r.audio) return x >= timeX(r.audio.start) && x <= timeX(r.audio.end) ? { audio: r.audio, part: 'move' } : null
  const b = r.bar
  if (!b) return null
  const x0 = timeX(b.start), x1 = timeX(b.end)
  if (x < x0 - EDGE / 2 || x > x1 + EDGE / 2) return null
  const edge = Math.min(EDGE, (x1 - x0) / 3)
  if (x <= x0 + edge && b.canTrimStart) return { bar: b, part: 'start' }
  if (x >= x1 - edge && b.canTrimEnd) return { bar: b, part: 'end' }
  return { bar: b, part: 'move' }
}

export function markersOf (prompt: ApiPrompt | null): TimelineMarker[] {
  const out: TimelineMarker[] = []
  for (const n of Object.values(prompt ?? {})) {
    const t = n.inputs?.times
    if (typeof t !== 'string' || !t.trim().startsWith('[')) continue
    let arr: unknown
    try { arr = JSON.parse(t) } catch { continue }
    if (Array.isArray(arr)) for (const v of arr) if (typeof v === 'number') out.push({ t: v, kind: 'beat' })
  }
  return out
}

export function mergeEdits (edits: InputEdit[]): InputEdit[] {
  const map = new Map<string, InputEdit>()
  for (const e of edits) map.set(`${e.node}\u0000${e.input}`, e)
  return [...map.values()]
}

export function reorderOrder (kids: string[], from: string, to: string, after: boolean): number[] | null {
  const a = kids.indexOf(from), b = kids.indexOf(to)
  if (a < 0 || b < 0 || a === b) return null
  const order = kids.map((_, i) => i).filter((i) => i !== a)
  const at = order.indexOf(b)
  order.splice(after ? at : at + 1, 0, a)
  return order.every((v, i) => v === i) ? null : order
}

export function rangeWithEdge (range: [number, number] | null, i: 0 | 1, t: number, duration: number): [number, number] {
  const r: [number, number] = range ? [range[0], range[1]] : [0, duration]
  r[i] = t
  if (r[1] <= r[0]) r[1 - i] = i === 0 ? duration : 0
  return r
}

export function selectInBox (rows: Row[], top: number, scrollY: number, t0: number, t1: number, ya: number, yb: number): string[] {
  const out: string[] = []
  for (const r of rows) {
    if (!r.bar) continue
    const ry = top + r.y - scrollY
    if (ry + r.h < ya || ry > yb) continue
    if (r.bar.end >= t0 && r.bar.start <= t1) out.push(r.bar.path)
  }
  return out
}

export function moveSet (m: TimelineModel, selected: ReadonlySet<string>, primary: Bar): Bar[] {
  const sel = m.bars.filter((b) => selected.has(b.path) && b.canMove)
  const paths = sel.map((s) => s.path)
  const bars = sel.filter((s) => !s.parent || !paths.some((p) => s.path.startsWith(p + '/')))
  return bars.includes(primary) ? bars : [primary]
}
