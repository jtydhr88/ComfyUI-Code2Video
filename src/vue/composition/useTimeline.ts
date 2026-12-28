import { useElementSize } from '@vueuse/core'
import { computed, type Ref, ref, shallowRef, watch } from 'vue'

import { applyChanges, type Bar, type BarChange, barEdits, moveRange, type TimelineModel } from '../../core/timeline'
import { fitView, followView, layoutRows, mergeEdits, RULER, rangeWithEdge, rowsHeight, THUMB_H, type View, zoomView } from '../../core/timelineView'
import type { EditBatch, InputEdit } from '../../core/types'
import type { Envelope } from '../../core/waveform'
import type { Thumbs } from './useMedia'

export interface TimelineEvents {
  seek: (t: number, transient: boolean) => void
  change: (batch: EditBatch, transient: boolean) => void
  range: (r: [number, number] | null) => void
  solo: (path: string | null) => void
}

export interface TimelineInputs {
  model: Ref<TimelineModel | null>
  time: Ref<number>
  solo: Ref<string | null>
  range: Ref<[number, number] | null>
  mix: Ref<Envelope | null>
  thumbs: Ref<Thumbs | null>
}

export function useTimeline (tracks: Ref<HTMLElement | null>, inp: TimelineInputs, on: TimelineEvents) {
  const { width, height } = useElementSize(tracks)
  const model = shallowRef<TimelineModel | null>(inp.model.value)
  const view = ref<View>({ t0: 0, t1: 5 })
  const scrollY = ref(0)
  const selected = shallowRef(new Set<string>())
  const collapsed = shallowRef(new Set<string>())
  const snap = ref(true)
  const guide = ref<number | null>(null)
  const hover = shallowRef<{ x: number; y: number } | null>(null)
  const dragging = ref(false)
  let fitted = false
  let pending: TimelineModel | null | undefined

  const rows = computed(() => layoutRows(model.value, collapsed.value, !!inp.mix.value))
  const top = computed(() => RULER + (inp.thumbs.value ? THUMB_H : 0))
  const maxScroll = computed(() => Math.max(0, rowsHeight(rows.value) - (height.value - top.value)))
  const pxPerSec = computed(() => width.value / Math.max(1e-6, view.value.t1 - view.value.t0))
  const timeX = (t: number) => (t - view.value.t0) * pxPerSec.value
  const xTime = (x: number) => view.value.t0 + x / pxPerSec.value
  const fps = computed(() => model.value?.fps ?? 30)

  function fit () {
    if (!model.value || width.value <= 0) return
    fitted = true
    view.value = fitView(model.value.duration)
  }

  function zoomAround (x: number, f: number) {
    view.value = zoomView(view.value, xTime(x), f, fps.value, model.value?.duration ?? 10)
  }

  function setModel (m: TimelineModel | null) {
    const durChanged = !model.value || !m || Math.abs(model.value.duration - m.duration) > 1e-6
    model.value = m
    if (!m) return
    const paths = new Set(m.bars.map((b) => b.path))
    selected.value = new Set([...selected.value].filter((p) => paths.has(p)))
    if (durChanged || !fitted) fit()
  }

  function holdModel (hold: boolean, discard = false) {
    dragging.value = hold
    if (hold) return
    if (discard) pending = undefined
    if (pending === undefined) return
    const m = pending
    pending = undefined
    setModel(m)
  }

  watch(inp.model, (m) => {
    if (dragging.value) pending = m
    else setModel(m)
  })
  watch(width, (w) => { if (w > 0 && !fitted) fit() })
  watch(maxScroll, (m) => { if (scrollY.value > m) scrollY.value = m })
  watch(inp.time, (t) => { if (!dragging.value) view.value = followView(view.value, t) })

  function setRange (r: [number, number] | null) {
    on.range(r && r[1] > r[0] ? r : null)
  }

  function rangeEdge (i: 0 | 1) {
    if (model.value) setRange(rangeWithEdge(inp.range.value, i, inp.time.value, model.value.duration))
  }

  function select (paths: Iterable<string>) {
    selected.value = new Set(paths)
  }

  function toggleSelect (path: string, additive: boolean) {
    if (!additive) { select([path]); return }
    const next = new Set(selected.value)
    if (next.has(path)) next.delete(path)
    else next.add(path)
    selected.value = next
  }

  function toggleCollapse (path: string) {
    const next = new Set(collapsed.value)
    if (next.has(path)) next.delete(path)
    else next.add(path)
    collapsed.value = next
  }

  function toggleSolo (path: string) {
    on.solo(inp.solo.value === path ? null : path)
  }

  function edits (base: TimelineModel, changes: BarChange[], mode: 'move' | 'start' | 'end'): InputEdit[] {
    const out: InputEdit[] = []
    for (const ch of changes) out.push(...barEdits(base.bars.find((b) => b.path === ch.path)!, ch, mode))
    return mergeEdits(out)
  }

  function commitChanges (changes: BarChange[], mode: 'move' | 'start' | 'end', label: string) {
    const m = model.value
    if (!m) return
    const inputs = edits(m, changes, mode)
    if (!inputs.length) return
    model.value = applyChanges(m, changes)
    on.change({ label, inputs }, false)
  }

  function nudge (frames: number, label: (bars: Bar[]) => string) {
    const m = model.value
    if (!m) return
    const bars = m.bars.filter((b) => selected.value.has(b.path) && b.canMove)
    if (!bars.length) return
    commitChanges(bars.map((b) => moveRange(b, frames / m.fps, m.fps)), 'move', label(bars))
  }

  const selectedBar = computed(() => (selected.value.size === 1 ? model.value?.bars.find((b) => selected.value.has(b.path)) ?? null : null))

  return {
    width, height, model, view, scrollY, selected, collapsed, snap, guide, hover, rows, top, maxScroll, pxPerSec, selectedBar,
    timeX, xTime, fit, zoomAround, holdModel, setRange, rangeEdge, select, toggleSelect, toggleCollapse, toggleSolo, edits, commitChanges, nudge,
  }
}

export type TimelineState = ReturnType<typeof useTimeline>
