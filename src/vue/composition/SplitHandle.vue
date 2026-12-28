<script setup lang="ts">
import { ref } from 'vue'

import { fractionPoint } from '../common/pointer'

const { min = 15, max = 85 } = defineProps<{ min?: number; max?: number }>()
const ratio = defineModel<number>({ required: true })
const dragging = ref(false)

const clamp = (v: number) => Math.max(min, Math.min(max, v))

function down (e: PointerEvent) {
  if (e.button !== 0) return
  e.preventDefault()
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  dragging.value = true
}

function move (e: PointerEvent) {
  if (!dragging.value) return
  const box = (e.currentTarget as HTMLElement).parentElement!
  ratio.value = clamp(fractionPoint(box, e)[1] * 100)
}

function key (e: KeyboardEvent) {
  const step = e.shiftKey ? 10 : 2
  if (e.key === 'ArrowUp') ratio.value = clamp(ratio.value - step)
  else if (e.key === 'ArrowDown') ratio.value = clamp(ratio.value + step)
  else if (e.key === 'Home') ratio.value = min
  else if (e.key === 'End') ratio.value = max
  else return
  e.preventDefault()
  e.stopPropagation()
}
</script>

<template>
  <div
    role="separator"
    aria-orientation="horizontal"
    tabindex="0"
    :aria-valuenow="Math.round(ratio)"
    :aria-valuemin="min"
    :aria-valuemax="max"
    :data-state="dragging ? 'drag' : 'inactive'"
    data-part="split"
    class="cv:relative cv:z-10 cv:flex cv:h-1.5 cv:w-full cv:shrink-0 cv:cursor-ns-resize cv:touch-none cv:items-center cv:justify-center cv:border-y cv:border-node-border cv:outline-none cv:after:h-0.5 cv:after:w-7 cv:after:rounded-full cv:after:bg-muted-foreground/50 cv:hover:after:bg-primary cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:data-[state=drag]:after:bg-primary"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="dragging = false"
    @pointercancel="dragging = false"
    @keydown="key"
  />
</template>
