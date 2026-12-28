import { type Ref, ref } from 'vue'

import { comp, dragHandle, type GraphBox, type GraphHit, type GraphView, graphValueAt, handleBezier, handlePoints, mapper, withComp } from '../../core/keyGraph'
import { localPoint } from '../common/pointer'
import type { KeyDocState } from './useKeyDoc'

const HIT = 7
const FPS = 100

interface Drag {
  kind: 'keys' | 'handle' | 'box' | 'pan'
  x: number
  y: number
  hit?: GraphHit
  snap?: Map<number, [number, number[]]>
  moved?: boolean
}

export function useGraphPointer (kd: KeyDocState, o: { view: Ref<GraphView>; box: () => GraphBox; channels: () => number; active: () => number; disabled: () => boolean; redraw: () => void }) {
  const mouse = ref<[number, number]>([-1, -1])
  const marquee = ref<[number, number, number, number] | null>(null)
  let drag: Drag | null = null

  const m = () => mapper(o.view.value, o.box())

  function showHandles (i: number): boolean {
    return kd.selected.value.has(i) || kd.selected.value.has(i + 1) || (drag?.kind === 'handle' && drag.hit?.i === i)
  }

  function hit (mx: number, my: number): GraphHit | null {
    const keys = kd.keys.value, ch = o.channels(), a = o.active(), mp = m()
    let best: GraphHit | null = null, bd = HIT
    keys.forEach((k, i) => {
      const d = Math.hypot(mx - mp.tx(k.t), my - mp.vy(comp(k, a, ch)))
      if (d <= bd) { bd = d; best = { i, part: 'key' } }
    })
    for (let i = 0; i < keys.length - 1; i++) {
      if (!showHandles(i)) continue
      const hb = handleBezier(keys, i, kd.defaultEasing.value)
      if (!hb) continue
      const [t1, v1, t2, v2] = handlePoints(keys, i, a, ch, hb.bezier)
      const d1 = Math.hypot(mx - mp.tx(t1), my - mp.vy(v1)), d2 = Math.hypot(mx - mp.tx(t2), my - mp.vy(v2))
      if (d1 < bd) { bd = d1; best = { i, part: 'h1' } }
      if (d2 < bd) { bd = d2; best = { i, part: 'h2' } }
    }
    return best
  }

  function local (e: MouseEvent): [number, number] {
    return localPoint(e.currentTarget as HTMLElement, e)
  }

  function down (e: PointerEvent) {
    if (kd.error.value || !o.channels()) return
    const [mx, my] = local(e)
    mouse.value = [mx, my]
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    if (e.button === 1 || (e.button === 0 && e.altKey)) { drag = { kind: 'pan', x: mx, y: my }; return }
    if (e.button !== 0) return
    const h = hit(mx, my)
    if (h && h.part !== 'key') {
      if (!o.disabled()) drag = { kind: 'handle', x: mx, y: my, hit: h }
      return
    }
    if (h) {
      if (e.shiftKey) kd.select(h.i, true)
      else if (!kd.selected.value.has(h.i)) kd.select(h.i)
      const keys = kd.keys.value, ch = o.channels()
      const snap = new Map<number, [number, number[]]>()
      for (const i of kd.selected.value) snap.set(i, [keys[i].t, ch === 1 ? [keys[i].value as number] : [...(keys[i].value as number[])]])
      if (!o.disabled()) drag = { kind: 'keys', x: mx, y: my, snap }
    } else {
      if (!e.shiftKey) kd.select(null)
      drag = { kind: 'box', x: mx, y: my }
    }
    o.redraw()
  }

  function move (e: PointerEvent) {
    const [mx, my] = local(e)
    const [px, py] = mouse.value
    mouse.value = [mx, my]
    const d = drag
    if (!d) { o.redraw(); return }
    const mp = m(), keys = kd.keys.value, ch = o.channels(), a = o.active(), v = o.view.value, box = o.box()
    if (d.kind === 'pan') {
      const dt = ((mx - px) / box.w) * (v.x1 - v.x0), dv = ((my - py) / (box.h - box.top)) * (v.y1 - v.y0)
      o.view.value = { x0: v.x0 - dt, x1: v.x1 - dt, y0: v.y0 + dv, y1: v.y1 + dv }
    } else if (d.kind === 'box') {
      marquee.value = [d.x, d.y, mx, my]
    } else if (d.kind === 'keys' && d.snap) {
      if (!d.moved && Math.hypot(mx - d.x, my - d.y) < 3) return
      d.moved = true
      let dt = mp.xt(mx) - mp.xt(d.x), dv = mp.yv(my) - mp.yv(d.y)
      if (e.shiftKey) { if (Math.abs(mx - d.x) > Math.abs(my - d.y)) dv = 0; else dt = 0 }
      for (const [i, [t0, v0]] of d.snap) {
        const prev = keys[i - 1], next = keys[i + 1]
        let t = Math.round((t0 + dt) * FPS) / FPS
        if (prev && !d.snap.has(i - 1)) t = Math.max(prev.t, t)
        if (next && !d.snap.has(i + 1)) t = Math.min(next.t, t)
        keys[i].t = Math.max(0, +t.toFixed(4))
        keys[i].value = withComp({ t: 0, value: ch === 1 ? v0[0] : v0 }, a, +(v0[a] + dv).toPrecision(6), ch)
      }
      kd.commit(true)
    } else if (d.kind === 'handle' && d.hit) {
      const hb = handleBezier(keys, d.hit.i, kd.defaultEasing.value)
      if (!hb) return
      keys[d.hit.i].easing = dragHandle(keys, d.hit.i, d.hit.part as 'h1' | 'h2', a, ch, hb.bezier, mp.xt(mx), mp.yv(my))
      kd.commit(true)
    }
    o.redraw()
  }

  function up () {
    const d = drag
    drag = null
    if (!d) return
    if (d.kind === 'box' && marquee.value) {
      const [x0, y0, x1, y1] = marquee.value
      const mp = m(), ch = o.channels(), a = o.active()
      const lo = [Math.min(x0, x1), Math.min(y0, y1)], hi = [Math.max(x0, x1), Math.max(y0, y1)]
      if (hi[0] - lo[0] > 3 || hi[1] - lo[1] > 3) {
        const next = new Set(kd.selected.value)
        kd.keys.value.forEach((k, i) => {
          const x = mp.tx(k.t), y = mp.vy(comp(k, a, ch))
          if (x >= lo[0] && x <= hi[0] && y >= lo[1] && y <= hi[1]) next.add(i)
        })
        kd.selected.value = next
      }
      marquee.value = null
    } else if ((d.kind === 'keys' && d.moved) || d.kind === 'handle') {
      kd.sort()
      kd.commit(false)
    }
    o.redraw()
  }

  function leave () {
    if (drag) return
    mouse.value = [-1, -1]
    o.redraw()
  }

  function wheel (e: WheelEvent) {
    e.preventDefault()
    const [mx, my] = local(e)
    const mp = m(), v = o.view.value
    const f = e.deltaY > 0 ? 1.12 : 1 / 1.12
    const ct = mp.xt(mx), cv = mp.yv(my)
    o.view.value = {
      x0: e.shiftKey ? v.x0 : ct - (ct - v.x0) * f,
      x1: e.shiftKey ? v.x1 : ct + (v.x1 - ct) * f,
      y0: e.ctrlKey ? v.y0 : cv - (cv - v.y0) * f,
      y1: e.ctrlKey ? v.y1 : cv + (v.y1 - cv) * f,
    }
    o.redraw()
  }

  function dbl (e: MouseEvent) {
    if (kd.error.value || !o.channels() || o.disabled()) return
    const [mx, my] = local(e)
    if (hit(mx, my) || my < o.box().top) return
    const mp = m(), keys = kd.keys.value, ch = o.channels(), a = o.active()
    const t = Math.max(0, Math.round(mp.xt(mx) * 100) / 100)
    const y = +mp.yv(my).toPrecision(4)
    let i = keys.findIndex((k) => k.t > t)
    if (i < 0) i = keys.length
    const value = ch === 1 ? y : Array.from({ length: ch }, (_, c) => (c === a ? y : +graphValueAt(keys, t, c, ch, kd.defaultEasing.value).toPrecision(6)))
    const prev = keys[i - 1]
    kd.insert({ t, value, ...(prev?.easing !== undefined ? { easing: prev.easing } : {}) }, i)
  }

  return { mouse, marquee, showHandles, hit, down, move, up, leave, wheel, dbl, local }
}
