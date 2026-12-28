import type { ApiPrompt, DescribedLayer, EditBatch, InputEdit, InputRef, PreviewInfo } from './types'

export interface Bar {
  path: string
  parent: string | null
  depth: number
  kind: string
  label: string
  start: number
  end: number
  parentStart: number
  parentEnd: number
  autoEnd: boolean
  canMove: boolean
  canTrimStart: boolean
  canTrimEnd: boolean
  locked: string | null
  derived: boolean
  stale: boolean
  children: string[]
  layer: DescribedLayer
}

export interface AudioBar {
  index: number
  label: string
  start: number
  end: number
  canMove: boolean
  node: string | null
  ref: InputRef | null
}

export interface TimelineModel {
  duration: number
  fps: number
  bars: Bar[]
  audio: AudioBar[]
  hasAudio: boolean
  compositionNode: string | null
}

const EPS = 1e-9
const CONTAINERS = new Set(['group', 'sequence', 'precomp'])
export const round6 = (v: number) => Math.round(v * 1e6) / 1e6

function editable(r: InputRef | null | undefined): boolean {
  return !!r && r.editable !== false
}

export function layerLabel(l: DescribedLayer, params?: Record<string, unknown> | null, empty?: string): string {
  if (l.name) return l.name
  const p = params || {}
  const text = (l.text ?? (typeof p.text === 'string' ? p.text : '')).replace(/\s+/g, ' ').trim()
  if (text) return text.length > 28 ? text.slice(0, 27) + '…' : text
  if (l.id) return l.id
  const cls = l.source?.class_type?.replace(/^C2V_/, '').replace(/Layer$/, '') || l.kind
  if (empty) return `${cls} · ${empty}`
  if (typeof p.shape === 'string') return `${cls} · ${p.shape}`
  if (typeof p.src === 'string') return p.src.startsWith('sha256:') ? `${cls} · from upstream` : `${cls} · ${p.src.replace(/^\w+:/, '').split('/').pop()!.slice(0, 24)}`
  if (typeof p.preset === 'string' && p.preset) return `${cls} · ${p.preset}`
  return cls
}

type Lyr = { params?: Record<string, unknown>; children?: Lyr[]; kind?: string }

export function layerParams(comp: Record<string, unknown> | undefined, path: string): Record<string, unknown> | null {
  if (!comp) return null
  let list = (comp.layers as Lyr[] | undefined) ?? []
  let cur: Lyr | undefined
  for (const part of path.split('/')) {
    cur = list[Number(part)]
    if (!cur) return null
    const inner = cur.kind === 'precomp' ? ((cur.params?.composition as { layers?: Lyr[] } | undefined)?.layers) : undefined
    list = cur.children ?? inner ?? []
  }
  return cur?.params ?? null
}

export interface BarNames { scene: (n: number) => string; audio: (n: number) => string; node?: (id: string) => { title?: string; part: string }; empty?: string }

export function buildModel(info: PreviewInfo, names: BarNames): TimelineModel {
  const byPath = new Map<string, Bar>()
  const bars: Bar[] = []
  const at = new Map<string, string>()
  const bare = new Set(info.told?.filter((x) => x.level === 'info' && x.text.includes('draws nothing')).map((x) => x.node))
  for (const l of info.layers || []) {
    const { title, part = '' } = (l.source && names.node?.(l.source.node)) || {}
    at.set(l.path, part)
    const opens = part && part !== (l.parent ? at.get(l.parent) : '') ? part.slice(part.lastIndexOf('/') + 1) : ''
    const given = l.name || title || ((CONTAINERS.has(l.kind) || !l.text) && opens)
    const parent = l.parent ? byPath.get(l.parent) : undefined
    const parentStart = parent ? parent.start : 0
    const parentEnd = parent ? parent.end : info.duration
    const src = l.source
    const s = src?.start ?? null, d = src?.duration ?? null
    const lockedWhy = !src ? 'no node input sets this layer\'s timing'
      : s && s.editable === false ? (s.why || (s.linked ? 'its start comes from another node\'s output' : 'locked'))
        : null
    const bar: Bar = {
      path: l.path, parent: l.parent, depth: l.depth, kind: l.kind,
      label: given || (parent?.kind === 'sequence' && !l.id ? names.scene(Number(l.path.split('/').pop()) + 1) : layerLabel(l, layerParams(info.composition, l.path), bare.has(l.source?.node ?? '') ? names.empty : undefined)),
      start: l.start, end: l.end, parentStart, parentEnd,
      autoEnd: (!d || !!d.auto) && Math.abs(l.end - parentEnd) < 1e-6,
      canMove: editable(s), canTrimStart: editable(s) && editable(d), canTrimEnd: editable(d),
      locked: lockedWhy ?? (!editable(d) && d ? (d.why || 'its duration comes from another node\'s output') : null),
      derived: !!src && (src.derived_by.length > 0 || Math.abs(s?.offset ?? 0) > EPS || (d?.scale != null && Math.abs(d.scale - 1) > EPS)),
      stale: !!l.stale, children: [], layer: l,
    }
    if (parent) parent.children.push(l.path)
    byPath.set(l.path, bar)
    bars.push(bar)
  }
  const audio: AudioBar[] = (info.audio_tracks || []).map((t) => ({
    index: t.index, label: names.audio(t.index + 1), start: t.start,
    end: t.duration != null ? t.start + t.duration : info.duration,
    canMove: editable(t.start_input), node: t.node, ref: t.start_input,
  }))
  return { duration: info.duration, fps: info.fps, bars, audio, hasAudio: !!info.audio, compositionNode: info.composition_node ?? null }
}

export function descendants(model: TimelineModel, path: string): Set<string> {
  const out = new Set<string>()
  const prefix = path + '/'
  for (const b of model.bars) if (b.path.startsWith(prefix)) out.add(b.path)
  return out
}

export interface BarChange { path: string; start: number; end: number; mode?: 'move' | 'start' | 'end' }

export function frameRound(t: number, fps: number): number {
  return round6(Math.round(t * fps) / fps)
}

export function moveRange(bar: Bar, dt: number, fps: number): BarChange {
  const len = bar.end - bar.start
  let start = bar.start + dt
  start = Math.max(bar.parentStart, start)
  start = frameRound(start, fps)
  const end = bar.autoEnd ? Math.max(start, bar.parentEnd) : start + len
  return { path: bar.path, start, end, mode: 'move' }
}

export function trimStartRange(bar: Bar, t: number, fps: number): BarChange {
  const minDur = 1 / fps
  const start = frameRound(Math.min(bar.end - minDur, Math.max(bar.parentStart, t)), fps)
  return { path: bar.path, start, end: bar.end, mode: 'start' }
}

export function trimEndRange(bar: Bar, t: number, fps: number): BarChange {
  const minDur = 1 / fps
  const end = frameRound(Math.max(bar.start + minDur, Math.min(bar.parentEnd, t)), fps)
  return { path: bar.path, start: bar.start, end, mode: 'end' }
}

export function barEdits(bar: Bar, change: BarChange, mode: 'move' | 'start' | 'end'): InputEdit[] {
  const src = bar.layer.source
  if (!src) return []
  const out: InputEdit[] = []
  const s = src.start, d = src.duration
  if ((mode === 'move' || mode === 'start') && s && editable(s) && Math.abs(change.start - bar.start) > EPS) {
    const local = change.start - bar.parentStart
    out.push({ node: s.node, input: s.input, value: round6(local - (s.offset ?? 0)), before: s.value })
  }
  if ((mode === 'start' || mode === 'end') && d && editable(d)) {
    const dur = change.end - change.start
    const scale = d.scale && d.scale > 0 ? d.scale : 1
    const val = round6(dur / scale)
    const old = typeof d.value === 'number' ? d.value : null
    if (old === null || Math.abs(old - val) > EPS) out.push({ node: d.node, input: d.input, value: val, before: d.value })
  }
  return out
}

export function audioEdits(a: AudioBar, newStart: number): InputEdit[] {
  if (!a.ref || !a.canMove) return []
  return [{ node: a.ref.node, input: a.ref.input, value: round6(Math.max(0, newStart)), before: a.ref.value }]
}

export interface SnapResult { value: number; guide: number | null }

export function snapEdges(edges: number[], candidates: number[], threshold: number): { delta: number; guide: number | null } {
  let best = Infinity, guide: number | null = null
  for (const e of edges) {
    for (const c of candidates) {
      const d = c - e
      if (Math.abs(d) < Math.abs(best) && Math.abs(d) <= threshold) { best = d; guide = c }
    }
  }
  return guide === null ? { delta: 0, guide: null } : { delta: best, guide }
}

export function snapCandidates(model: TimelineModel, exclude: Set<string>, extra: number[]): number[] {
  const out = new Set<number>([0, model.duration, ...extra])
  for (const b of model.bars) {
    if (exclude.has(b.path)) continue
    out.add(b.start)
    out.add(b.end)
  }
  for (const a of model.audio) { out.add(a.start); out.add(a.end) }
  return [...out].filter((v) => Number.isFinite(v))
}

export function applyChanges(model: TimelineModel, changes: BarChange[]): TimelineModel {
  const map = new Map(changes.map((c) => [c.path, c]))
  const bars = model.bars.map((b) => {
    const c = map.get(b.path)
    if (!c) return b
    return { ...b, start: c.start, end: c.end, autoEnd: c.mode === 'move' ? b.autoEnd : false }
  })
  for (const c of changes) {
    const old = model.bars.find((b) => b.path === c.path)
    if (!old) continue
    const ds = c.start - old.start
    if (Math.abs(ds) < EPS) continue
    const kids = descendants(model, c.path)
    for (let i = 0; i < bars.length; i++) {
      if (!kids.has(bars[i].path) || map.has(bars[i].path)) continue
      bars[i] = { ...bars[i], start: bars[i].start + ds, end: bars[i].end + ds, parentStart: bars[i].parentStart + ds, parentEnd: bars[i].parentEnd + ds }
    }
  }
  return { ...model, bars }
}

export interface ReorderSlot { node: string; group: string; keys: string[] }

const AUTOGROW_KEY = /^([A-Za-z_]\w*)\.([A-Za-z_]*?)(\d+)$/

export function autogrowGroups(inputs: Record<string, unknown>): Map<string, string[]> {
  const groups = new Map<string, { k: string; i: number }[]>()
  for (const [k, v] of Object.entries(inputs)) {
    const m = k.match(AUTOGROW_KEY)
    if (!m || v == null) continue
    const list = groups.get(m[1]) ?? []
    list.push({ k, i: +m[3] })
    groups.set(m[1], list)
  }
  const out = new Map<string, string[]>()
  for (const [g, list] of groups) out.set(g, list.sort((a, b) => a.i - b.i).map((x) => x.k))
  return out
}

const LAYER_GROUPS = ['layers', 'scenes']

export function reorderSlot(prompt: ApiPrompt | null, model: TimelineModel, parentPath: string | null): ReorderSlot | null {
  if (!prompt) return null
  const node = parentPath === null ? model.compositionNode : model.bars.find((b) => b.path === parentPath)?.layer.source?.node
  if (!node || !prompt[node]) return null
  const children = model.bars.filter((b) => b.parent === parentPath)
  const groups = autogrowGroups(prompt[node].inputs || {})
  for (const g of LAYER_GROUPS) {
    const keys = groups.get(g)
    if (keys && keys.length === children.length && keys.length > 1) return { node, group: g, keys }
  }
  return null
}

export function applyReorderToPrompt(prompt: ApiPrompt, slot: ReorderSlot, order: number[]): void {
  const ins = prompt[slot.node].inputs
  const vals = slot.keys.map((k) => ins[k])
  slot.keys.forEach((k, i) => { ins[k] = vals[order[i]] })
}

export function applyEditsToPrompt(prompt: ApiPrompt, batch: EditBatch): void {
  for (const e of batch.inputs) if (prompt[e.node]) prompt[e.node].inputs[e.input] = e.value
}

export interface Tick { t: number; major: boolean; label: string | null }

const STEPS = [0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600]

export function rulerTicks(t0: number, t1: number, pxPerSec: number, fps: number, minPx = 80, beat?: (n: number) => string): Tick[] {
  const frame = 1 / fps
  const frameSteps = beat ? [] : [1, 2, 5, 10].map((n) => n * frame).filter((s) => s < 0.1)
  const all = [...frameSteps, ...STEPS]
  const major = all.find((s) => s * pxPerSec >= minPx) ?? STEPS[STEPS.length - 1]
  const divisors = [...all.filter((m) => m < major), ...(beat ? [] : [frame])].filter((m) => Math.abs(major / m - Math.round(major / m)) < 1e-6)
  const minor = divisors.filter((m) => m * pxPerSec >= 10).sort((x, y) => x - y)[0] ?? major
  const ticks: Tick[] = []
  const start = Math.floor(t0 / minor) * minor
  for (let i = 0, t = start; t <= t1 + minor && i < 5000; i++, t = start + i * minor) {
    const isMajor = Math.abs(t / major - Math.round(t / major)) < 1e-6
    ticks.push({ t: round6(t), major: isMajor, label: isMajor ? (beat ? beat(+t.toFixed(2)) : formatTick(t, major, fps)) : null })
  }
  return ticks
}

function formatTick(t: number, step: number, fps: number): string {
  if (step < 0.1) return `${Math.round(t * fps)}f`
  if (t >= 60) {
    const m = Math.floor(t / 60), s = t - m * 60
    return `${m}:${(step < 1 ? s.toFixed(1) : Math.round(s).toString()).padStart(step < 1 ? 4 : 2, '0')}`
  }
  return step < 1 ? `${+t.toFixed(2)}s` : `${Math.round(t)}s`
}

export function formatTime(t: number, fps: number): string {
  const f = Math.round(t * fps)
  const s = t.toFixed(2)
  return `${s}s · f${f}`
}

export function timecode(t: number, fps: number): string {
  const f = Math.round(t * fps)
  const r = Math.round(fps)
  const ff = f % r, secs = Math.floor(f / r)
  return `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}:${String(ff).padStart(2, '0')}`
}
