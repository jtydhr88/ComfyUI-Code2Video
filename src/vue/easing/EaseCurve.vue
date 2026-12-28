<script setup lang="ts">
import { useRafFn } from '@vueuse/core'
import { computed, ref } from 'vue'

import { type Bezier, type Easing } from '../../core/easing'
import { easeY, moveHandle, yRange } from '../../core/easeEdit'
import { localPoint } from '../common/pointer'

const { value, handles, disabled = false } = defineProps<{ value: Easing | null; handles: Bezier | null; disabled?: boolean }>()
const emit = defineEmits<{ drag: [bezier: Bezier, final: boolean] }>()

const S = 176
const PAD = 14
const range = computed(() => yRange(value))
const X = (v: number) => PAD + v * (S - 2 * PAD)
const Y = (v: number) => S - PAD - ((v - range.value[0]) / (range.value[1] - range.value[0])) * (S - 2 * PAD)
const IX = (px: number) => (px - PAD) / (S - 2 * PAD)
const IY = (py: number) => range.value[0] + ((S - PAD - py) / (S - 2 * PAD)) * (range.value[1] - range.value[0])

const path = computed(() => Array.from({ length: 161 }, (_, i) => `${i ? 'L' : 'M'}${X(i / 160).toFixed(2)} ${Y(easeY(value, i / 160)).toFixed(2)}`).join(''))
const pts = computed(() => (handles ? [[handles[0], handles[1]], [handles[2], handles[3]]] as [number, number][] : []))

const dot = ref(0)
const t0 = performance.now()
useRafFn(({ timestamp }) => {
  const p = ((timestamp - t0) % 2100) / 1600
  dot.value = Math.max(-0.2, Math.min(1.2, easeY(value, Math.min(1, p))))
})

let drag: { which: 0 | 1; el: SVGSVGElement; last: Bezier } | null = null

function down (e: PointerEvent) {
  if (!handles || disabled) return
  const el = e.currentTarget as SVGSVGElement
  const [px, py] = localPoint(el, e)
  const d = pts.value.map(([x, y]) => Math.hypot(px - X(x), py - Y(y)))
  if (Math.min(...d) > 14) return
  e.preventDefault()
  el.setPointerCapture(e.pointerId)
  drag = { which: d[0] <= d[1] ? 0 : 1, el, last: handles }
}

function move (e: PointerEvent) {
  if (!drag) return
  const [px, py] = localPoint(drag.el, e)
  drag.last = moveHandle(handles ?? drag.last, drag.which, IX(px), IY(py), e.shiftKey)
  emit('drag', drag.last, false)
}

function up () {
  if (!drag) return
  const last = drag.last
  drag = null
  emit('drag', last, true)
}
</script>

<template>
  <div class="cv:flex cv:flex-col cv:gap-1.5">
    <svg
      :viewBox="`0 0 ${S} ${S}`"
      :class="['cv:size-44 cv:touch-none cv:rounded-md cv:bg-input cv:text-foreground', handles && !disabled ? 'cv:cursor-crosshair' : '']"
      role="img"
      :aria-label="$t('easing.curve')"
      data-part="ease-curve"
      @pointerdown="down"
      @pointermove="move"
      @pointerup="up"
      @pointercancel="up"
    >
      <g class="cv:text-node-border" stroke="currentColor" stroke-dasharray="3 3">
        <line :x1="X(0)" :y1="Y(0)" :x2="X(1)" :y2="Y(0)" />
        <line :x1="X(0)" :y1="Y(1)" :x2="X(1)" :y2="Y(1)" />
      </g>
      <line :x1="X(0)" :y1="Y(0)" :x2="X(1)" :y2="Y(1)" class="cv:text-muted-foreground" stroke="currentColor" stroke-opacity="0.5" />
      <path :d="path" fill="none" stroke="currentColor" stroke-width="2" data-part="ease-path" />
      <g v-if="handles" class="cv:text-primary">
        <line :x1="X(0)" :y1="Y(0)" :x2="X(pts[0][0])" :y2="Y(pts[0][1])" stroke="currentColor" stroke-width="1.2" />
        <line :x1="X(1)" :y1="Y(1)" :x2="X(pts[1][0])" :y2="Y(pts[1][1])" stroke="currentColor" stroke-width="1.2" />
        <g v-for="([x, y], i) in pts" :key="i" data-part="ease-handle">
          <circle :cx="X(x)" :cy="Y(y)" r="5" fill="currentColor" />
          <circle :cx="X(x)" :cy="Y(y)" r="2" class="cv:fill-popover" />
        </g>
      </g>
      <circle :cx="X(0)" :cy="Y(0)" r="3" fill="currentColor" />
      <circle :cx="X(1)" :cy="Y(1)" r="3" fill="currentColor" />
    </svg>
    <div class="cv:relative cv:h-3.5 cv:w-44 cv:rounded-full cv:bg-input" aria-hidden="true">
      <i class="cv:absolute cv:top-0.5 cv:-ml-[5px] cv:size-2.5 cv:rounded-full cv:bg-primary" :style="{ left: `calc(7px + (100% - 14px) * ${dot})` }" />
    </div>
  </div>
</template>
