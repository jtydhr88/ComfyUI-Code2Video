import { useTimeoutFn } from '@vueuse/core'
import { computed, type Ref, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { type AudioBar, applyChanges, audioEdits, type Bar, type BarChange, descendants, frameRound, moveRange, snapCandidates, snapEdges, type TimelineModel, trimEndRange, trimStartRange } from '../../core/timeline'
import { hitTest, moveSet, panView, selectInBox, type TimelineMarker, type View } from '../../core/timelineView'
import type { EditBatch } from '../../core/types'
import { localPoint } from '../common/pointer'
import type { TimelineState } from './useTimeline'

type Mode = 'move' | 'start' | 'end' | 'audio' | 'scrub' | 'box' | 'pan'
interface Drag { mode: Mode; x0: number; y0: number; t0: number; bars: Bar[]; primary?: Bar; audio?: AudioBar; moved: boolean; base: TimelineModel; sel0?: Set<string>; view0?: View; batch?: EditBatch }

export interface PointerEvents {
  seek: (t: number, transient: boolean) => void
  change: (batch: EditBatch, transient: boolean) => void
  open: (bar: Bar) => void
  togglePlay: () => void
  undo: () => void
  redo: () => void
}

export function useTimelinePointer (canvas: Ref<HTMLCanvasElement | null>, tl: TimelineState, time: Ref<number>, markers: Ref<TimelineMarker[]>, on: PointerEvents) {
  const { t } = useI18n()
  const drag = shallowRef<Drag | null>(null)
  const tip = shallowRef<{ x: number; y: number; text: string } | null>(null)
  const cursor = ref('default')
  const box = computed(() => {
    const d = drag.value, h = tl.hover.value
    return d?.mode === 'box' && h ? { x0: d.x0, y0: d.y0, x1: h.x, y1: h.y } : null
  })
  const hoverBar = computed(() => {
    const h = tl.hover.value
    return h ? hitTest(tl.rows.value, tl.timeX, tl.top.value, tl.scrollY.value, h.x, h.y)?.bar ?? null : null
  })
  const flash = useTimeoutFn(() => { if (!drag.value) tip.value = null }, 2200, { immediate: false })

  function local (e: MouseEvent) {
    const [x, y] = localPoint(canvas.value!, e)
    return { x, y }
  }

  function hitAt (x: number, y: number) {
    return hitTest(tl.rows.value, tl.timeX, tl.top.value, tl.scrollY.value, x, y)
  }

  function marks () {
    return markers.value.map((k) => k.t)
  }

  function scrubTo (x: number, transient: boolean, free: boolean) {
    const m = tl.model.value!
    let tt = Math.max(0, Math.min(m.duration, tl.xTime(x)))
    if (tl.snap.value && !free) {
      const s = snapEdges([tt], snapCandidates(m, new Set(), marks()), 6 / tl.pxPerSec.value)
      tt += s.delta
      tl.guide.value = s.guide
    }
    tt = Math.max(0, Math.min(m.duration - 1 / m.fps, frameRound(tt, m.fps)))
    on.seek(tt, transient)
  }

  function showTip (x: number, y: number, text: string) {
    tip.value = { x, y, text }
  }

  function start (e: PointerEvent, d: Drag) {
    drag.value = d
    tl.holdModel(true)
    canvas.value!.setPointerCapture(e.pointerId)
  }

  function down (e: PointerEvent) {
    const m = tl.model.value
    if (!m) return
    const { x, y } = local(e)
    tl.hover.value = { x, y }
    const base = { x0: x, y0: y, t0: tl.xTime(x), bars: [], moved: false, base: m }
    if (e.button === 1 || (e.button === 0 && e.altKey && e.shiftKey)) { start(e, { ...base, mode: 'pan', view0: { ...tl.view.value } }); return }
    if (e.button !== 0) return
    if (y < tl.top.value) {
      start(e, { ...base, mode: 'scrub' })
      scrubTo(x, true, e.altKey)
      return
    }
    const hit = hitAt(x, y)
    const additive = e.shiftKey || e.ctrlKey || e.metaKey
    if (hit?.audio) {
      if (hit.audio.canMove) start(e, { ...base, mode: 'audio', audio: hit.audio })
      return
    }
    if (!hit?.bar) {
      if (!additive) tl.select([])
      start(e, { ...base, mode: 'box', sel0: new Set(tl.selected.value) })
      return
    }
    const b = hit.bar
    if (additive) tl.toggleSelect(b.path, true)
    else if (!tl.selected.value.has(b.path)) tl.toggleSelect(b.path, false)
    if (b.locked && hit.part === 'move') { showTip(x, y, b.locked); flash.start(); return }
    const bars = hit.part === 'move' ? moveSet(m, tl.selected.value, b) : [b]
    start(e, { ...base, mode: hit.part, bars, primary: b })
  }

  function autoScroll (x: number) {
    const v = tl.view.value
    const span = v.t1 - v.t0
    if (x > tl.width.value - 24) tl.view.value = panView(v, span * 0.02)
    else if (x < 24 && v.t0 > -span * 0.1) tl.view.value = panView(v, -span * 0.02)
  }

  function emitLive (d: Drag, batch: EditBatch) {
    d.batch = batch
    if (batch.inputs.length) on.change(batch, true)
  }

  function move (e: PointerEvent) {
    const d = drag.value
    if (!d) { hoverMove(e); return }
    const { x, y } = local(e)
    tl.hover.value = { x, y }
    if (d.mode === 'pan') { tl.view.value = panView(d.view0!, -(x - d.x0) / tl.pxPerSec.value); return }
    if (d.mode === 'scrub') { scrubTo(x, true, e.altKey); return }
    if (d.mode === 'box') {
      tl.select([...d.sel0!, ...selectInBox(tl.rows.value, tl.top.value, tl.scrollY.value, tl.xTime(Math.min(x, d.x0)), tl.xTime(Math.max(x, d.x0)), Math.min(y, d.y0), Math.max(y, d.y0))])
      return
    }
    if (!d.moved && Math.abs(x - d.x0) < 3) return
    d.moved = true
    autoScroll(x)
    const dt = tl.xTime(x) - d.t0
    const fps = d.base.fps
    const free = !tl.snap.value || e.altKey
    const thr = 6 / tl.pxPerSec.value
    tl.guide.value = null
    if (d.mode === 'audio' && d.audio) {
      const len = d.audio.end - d.audio.start
      let s = Math.max(0, d.audio.start + dt)
      if (!free) {
        const sn = snapEdges([s, s + len], snapCandidates(d.base, new Set(), [time.value, ...marks()]), thr)
        s += sn.delta
        tl.guide.value = sn.guide
      }
      s = frameRound(s, fps)
      tl.model.value = { ...d.base, audio: d.base.audio.map((a) => (a === d.audio ? { ...a, start: s, end: s + len } : a)) }
      emitLive(d, { label: t('composition.moveAudio'), inputs: audioEdits(d.audio, s) })
      return
    }
    const exclude = new Set<string>()
    for (const b of d.bars) { exclude.add(b.path); for (const k of descendants(d.base, b.path)) exclude.add(k) }
    const cand = free ? [] : snapCandidates(d.base, exclude, [time.value, ...marks()])
    const p = d.primary!
    let changes: BarChange[] = []
    if (d.mode === 'move') {
      let delta = dt
      if (!free) {
        const sn = snapEdges(p.autoEnd ? [p.start + dt] : [p.start + dt, p.end + dt], cand, thr)
        delta += sn.delta
        tl.guide.value = sn.guide
      }
      delta = Math.max(-Math.min(...d.bars.map((b) => b.start - b.parentStart)), delta)
      changes = d.bars.map((b) => moveRange(b, delta, fps))
    } else {
      let tt = (d.mode === 'start' ? p.start : p.end) + dt
      if (!free) { const sn = snapEdges([tt], cand, thr); tt += sn.delta; tl.guide.value = sn.guide }
      changes = [d.mode === 'start' ? trimStartRange(p, tt, fps) : trimEndRange(p, tt, fps)]
    }
    const next = applyChanges(d.base, changes)
    tl.model.value = next
    const label = d.mode === 'move'
      ? t('composition.moveLabel', { name: d.bars.length > 1 ? t('composition.layers', { n: d.bars.length }) : p.label })
      : t('composition.trimLabel', { name: p.label })
    emitLive(d, { label, inputs: tl.edits(d.base, changes, d.mode as 'move' | 'start' | 'end') })
    const sb = next.bars.find((b) => b.path === p.path)!
    const len = (sb.end - sb.start).toFixed(2)
    showTip(x, y, d.mode === 'end' ? t('composition.tipEnd', { t: sb.end.toFixed(2), len }) : d.mode === 'start' ? t('composition.tipTrim', { t: sb.start.toFixed(2), len }) : t('composition.tipStart', { t: sb.start.toFixed(2) }))
  }

  function up (e: PointerEvent) {
    const d = drag.value
    drag.value = null
    tl.guide.value = null
    tip.value = null
    if (canvas.value?.hasPointerCapture(e.pointerId)) canvas.value.releasePointerCapture(e.pointerId)
    if (!d) return
    const edited = d.moved && ['move', 'start', 'end', 'audio'].includes(d.mode)
    tl.holdModel(false, edited)
    if (d.mode === 'scrub') { on.seek(time.value, false); return }
    if (d.mode === 'box' || d.mode === 'pan') return
    if (!d.moved) {
      tl.model.value = d.base
      if (!(e.shiftKey || e.ctrlKey || e.metaKey) && d.primary) tl.toggleSelect(d.primary.path, false)
      return
    }
    if (d.batch?.inputs.length) on.change(d.batch, false)
  }

  function hoverMove (e: PointerEvent) {
    const p = local(e)
    tl.hover.value = p
    const hit = hitAt(p.x, p.y)
    let cur = 'default', text = ''
    if (p.y < tl.top.value) cur = 'ew-resize'
    else if (hit?.bar) {
      if (hit.bar.locked && hit.part === 'move') { cur = 'not-allowed'; text = hit.bar.locked }
      else cur = hit.part === 'move' ? 'grab' : 'ew-resize'
    } else if (hit?.audio) cur = hit.audio.canMove ? 'grab' : 'not-allowed'
    cursor.value = cur
    tip.value = text ? { ...p, text } : null
  }

  function leave () {
    if (drag.value) return
    tl.hover.value = null
    tip.value = null
  }

  function dbl (e: MouseEvent) {
    const { x, y } = local(e)
    const hit = hitAt(x, y)
    if (hit?.bar) on.open(hit.bar)
  }

  function key (e: KeyboardEvent) {
    const k = e.key
    const mod = e.ctrlKey || e.metaKey
    const m = tl.model.value
    if (mod && (k === 'z' || k === 'Z')) { if (e.shiftKey) on.redo(); else on.undo() }
    else if (mod && (k === 'y' || k === 'Y')) on.redo()
    else if (k === 'ArrowLeft' || k === 'ArrowRight') {
      const n = (k === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 10 : 1)
      if (tl.selected.value.size && e.altKey) tl.nudge(n, (bars) => t('composition.nudgeLabel', { name: bars.length > 1 ? t('composition.layers', { n: bars.length }) : bars[0].label }))
      else if (m) on.seek(Math.max(0, Math.min(m.duration, time.value + n / m.fps)), false)
    } else if (k === ' ') on.togglePlay()
    else if (k === 'f' || k === 'F') tl.fit()
    else if (k === 'i' || k === 'I') tl.rangeEdge(0)
    else if (k === 'o' || k === 'O') tl.rangeEdge(1)
    else if (k === '+' || k === '=') tl.zoomAround(tl.timeX(time.value), 1 / 1.4)
    else if (k === '-') tl.zoomAround(tl.timeX(time.value), 1.4)
    else if (k === 'Home') on.seek(0, false)
    else if (k === 'End' && m) on.seek(m.duration, false)
    else if (k === 'Escape') tl.select([])
    else return
    e.preventDefault()
    e.stopPropagation()
  }

  function wheel (e: WheelEvent) {
    if (!tl.model.value || !canvas.value) return
    e.preventDefault()
    e.stopPropagation()
    const x = Math.max(0, Math.min(tl.width.value, local(e).x))
    const f = e.deltaY > 0 ? 1.15 : 1 / 1.15
    if (e.ctrlKey || e.metaKey || e.altKey) tl.zoomAround(x, f)
    else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) tl.view.value = panView(tl.view.value, ((e.shiftKey ? e.deltaY : e.deltaX) / tl.pxPerSec.value) * 0.8)
    else if (tl.maxScroll.value <= 0) tl.zoomAround(x, f)
    else tl.scrollY.value = Math.max(0, Math.min(tl.maxScroll.value, tl.scrollY.value + e.deltaY * 0.5))
  }

  function at (e: MouseEvent) {
    const p = local(e)
    return { hit: hitAt(p.x, p.y), t: tl.xTime(p.x) }
  }

  return { drag, tip, cursor, box, hoverBar, down, move, up, leave, dbl, key, wheel, at }
}
