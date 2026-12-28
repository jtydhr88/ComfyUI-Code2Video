<script setup lang="ts">
import { useElementSize } from '@vueuse/core'
import { computed, ref } from 'vue'

import type { Contour, Pt } from '../../core/path'
import { addPoint, anchorPos, insertOnSegment, moveAnchor, moveHandle, type PathState, pullHandles, removeSel, toggleSmooth } from '../../core/pathEdit'
import { nearestOnPath } from '../../core/pathGeometry'
import { fitView, fromPx, type HandleRef, type Sel, svgPathPx, toPx, visibleHandles } from '../../core/pathView'
import { localPoint } from '../common/pointer'

const props = defineProps<{
  state: PathState
  shape: Contour[]
  aspect: number
  image: string | null
  marker: Pt | null
  disabled?: boolean
}>()

const emit = defineEmits<{ edit: [transient: boolean] }>()

const box = ref<HTMLDivElement>()
const svg = ref<SVGSVGElement>()
const { width, height } = useElementSize(box)

const view = computed(() => fitView(width.value, height.value, props.aspect))
const px = (p: Pt) => toPx(view.value, p)
const bezier = computed(() => props.state.mode === 'bezier')
const pathD = computed(() => svgPathPx(props.shape, view.value))
const grid = computed(() => Array.from({ length: 9 }, (_, i) => (i + 1) / 10))
const handles = computed(() => bezier.value ? visibleHandles(props.shape, props.state.sel).map((h) => {
  const a = props.shape[h.c].anchors[h.k]
  return { h, A: px(a.p), Q: px(a[h.which]) }
}) : [])
const anchors = computed(() => props.shape.flatMap((ct, c) => ct.anchors.map((a, k) => ({
  c, k, P: px(a.p), smooth: a.smooth, first: k === 0, on: props.state.sel?.c === c && props.state.sel.k === k,
}))))
const markerPx = computed(() => props.marker ? px(props.marker) : null)

type Drag = { kind: 'anchor'; sel: Sel; dx: number; dy: number } | { kind: 'handle'; h: HandleRef } | { kind: 'pull'; sel: Sel }

let drag: Drag | null = null
let changed = false

function local (e: PointerEvent | MouseEvent): Pt {
  return localPoint(svg.value!, e)
}

function hitAnchor (P: Pt): Sel | null {
  let best: Sel | null = null, bd = 9
  for (const a of anchors.value) {
    const d = Math.hypot(a.P[0] - P[0], a.P[1] - P[1])
    if (d < bd) { bd = d; best = { c: a.c, k: a.k } }
  }
  return best
}

function down (e: PointerEvent) {
  if (e.button !== 0 || props.disabled) return
  box.value!.focus({ preventScroll: true })
  const P = local(e), q = fromPx(view.value, P)
  const s = props.state
  changed = false
  const hh = handles.value.find((x) => Math.hypot(x.Q[0] - P[0], x.Q[1] - P[1]) < 8)
  const hit = hh ? null : hitAnchor(P)
  if (hh) drag = { kind: 'handle', h: hh.h }
  else if (hit) {
    s.sel = hit
    const p = anchorPos(s, hit)!
    drag = { kind: 'anchor', sel: hit, dx: p[0] - q[0], dy: p[1] - q[1] }
  } else {
    const near = nearestOnPath(props.shape, q, px)
    const sel = near && near.dist < 6 ? insertOnSegment(s, near.c, near.k, near.t, near.p) : addPoint(s, q)
    changed = true
    drag = bezier.value && !(near && near.dist < 6) ? { kind: 'pull', sel } : { kind: 'anchor', sel, dx: 0, dy: 0 }
    emit('edit', true)
  }
  box.value!.setPointerCapture(e.pointerId)
}

function move (e: PointerEvent) {
  if (!drag) return
  const q = fromPx(view.value, local(e))
  const s = props.state
  if (drag.kind === 'anchor') moveAnchor(s, drag.sel, [q[0] + drag.dx, q[1] + drag.dy])
  else if (drag.kind === 'handle') moveHandle(s, drag.h, q, e.altKey)
  else {
    const p = anchorPos(s, drag.sel)!
    if (Math.hypot((q[0] - p[0]) * view.value.sw, (q[1] - p[1]) * view.value.sh) < 4) return
    pullHandles(s, drag.sel, q)
  }
  changed = true
  emit('edit', true)
}

function up (e: PointerEvent) {
  if (!drag) return
  drag = null
  if (box.value!.hasPointerCapture(e.pointerId)) box.value!.releasePointerCapture(e.pointerId)
  if (changed) emit('edit', false)
}

function dbl (e: MouseEvent) {
  if (!bezier.value || props.disabled) return
  const hit = hitAnchor(local(e))
  if (!hit) return
  toggleSmooth(props.state, hit)
  emit('edit', false)
}

function key (e: KeyboardEvent) {
  if ((e.key === 'Delete' || e.key === 'Backspace') && props.state.sel && !props.disabled) {
    e.preventDefault()
    e.stopPropagation()
    removeSel(props.state)
    emit('edit', false)
  }
}
</script>

<template>
  <div
    ref="box"
    tabindex="0"
    role="application"
    :aria-label="$t('pathEditor.canvas')"
    :aria-disabled="disabled"
    data-part="path-stage"
    class="cv:relative cv:min-h-30 cv:w-full cv:flex-1 cv:cursor-crosshair cv:touch-none cv:rounded-sm cv:outline-none cv:focus-visible:ring-1 cv:focus-visible:ring-ring"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @pointercancel="up"
    @dblclick="dbl"
    @keydown="key"
  >
    <svg ref="svg" class="cv:absolute cv:inset-0 cv:size-full cv:select-none" :viewBox="`0 0 ${width} ${height}`">
      <rect :x="view.ox" :y="view.oy" :width="view.sw" :height="view.sh" class="cv:fill-stage" />
      <image v-if="image" :href="image" :x="view.ox" :y="view.oy" :width="view.sw" :height="view.sh" preserveAspectRatio="none" />
      <g v-else class="cv:stroke-muted-foreground" stroke-width="1">
        <line v-for="g in grid" :key="'x' + g" :x1="view.ox + g * view.sw" :x2="view.ox + g * view.sw" :y1="view.oy" :y2="view.oy + view.sh" :stroke-opacity="g === 0.5 ? 0.45 : 0.18" />
        <line v-for="g in grid" :key="'y' + g" :y1="view.oy + g * view.sh" :y2="view.oy + g * view.sh" :x1="view.ox" :x2="view.ox + view.sw" :stroke-opacity="g === 0.5 ? 0.45 : 0.18" />
      </g>
      <rect :x="view.ox + 0.5" :y="view.oy + 0.5" :width="Math.max(0, view.sw - 1)" :height="Math.max(0, view.sh - 1)" fill="none" class="cv:stroke-node-border" />
      <path :d="pathD" fill="none" stroke="black" stroke-opacity="0.55" stroke-width="4" stroke-linejoin="round" />
      <path :d="pathD" fill="none" class="cv:stroke-primary" stroke-width="2" stroke-linejoin="round" />
      <g v-for="x in handles" :key="`${x.h.c}-${x.h.k}-${x.h.which}`" class="cv:stroke-foreground">
        <line :x1="x.A[0]" :y1="x.A[1]" :x2="x.Q[0]" :y2="x.Q[1]" stroke-width="1" />
        <circle :cx="x.Q[0]" :cy="x.Q[1]" r="4" class="cv:fill-popover" stroke-width="1.2" />
      </g>
      <template v-for="a in anchors" :key="`${a.c}-${a.k}`">
        <rect
          v-if="bezier && !a.smooth"
          :x="a.P[0] - (a.first ? 5.5 : 4.5)" :y="a.P[1] - (a.first ? 5.5 : 4.5)" :width="a.first ? 11 : 9" :height="a.first ? 11 : 9"
          :class="a.on ? 'cv:fill-primary cv:stroke-foreground' : 'cv:fill-popover cv:stroke-primary'" :stroke-width="a.first ? 2.5 : 1.5"
        />
        <circle
          v-else
          :cx="a.P[0]" :cy="a.P[1]" :r="a.first ? 6 : 5"
          :class="a.on ? 'cv:fill-primary cv:stroke-foreground' : 'cv:fill-popover cv:stroke-primary'" :stroke-width="a.first ? 2.5 : 1.5"
        />
      </template>
      <g v-if="markerPx" class="cv:stroke-playhead" stroke-width="2" fill="none">
        <circle :cx="markerPx[0]" :cy="markerPx[1]" r="9" />
        <path :d="`M${markerPx[0] - 14} ${markerPx[1]}h28M${markerPx[0]} ${markerPx[1] - 14}v28`" />
      </g>
    </svg>
  </div>
</template>
