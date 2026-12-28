<script setup lang="ts">
import { computed } from 'vue'

import { fractionPoint } from './pointer'

const { hue, saturation, value } = defineProps<{ hue: number; saturation: number; value: number }>()
const emit = defineEmits<{ update: [saturation: number, value: number, final: boolean] }>()

const handle = computed(() => ({ left: `${saturation}%`, top: `${100 - value}%` }))

function fromPointer (e: PointerEvent, final: boolean) {
  const [fx, fy] = fractionPoint(e.currentTarget as HTMLElement, e)
  const x = Math.max(0, Math.min(1, fx))
  const y = Math.max(0, Math.min(1, fy))
  emit('update', Math.round(x * 100), Math.round((1 - y) * 100), final)
}

function down (e: PointerEvent) {
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  fromPointer(e, false)
}

function move (e: PointerEvent) {
  if ((e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) fromPointer(e, false)
}

function up (e: PointerEvent) {
  if ((e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) fromPointer(e, true)
}

function key (e: KeyboardEvent) {
  const d = e.shiftKey ? 10 : 1
  const moves: Record<string, [number, number]> = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, d], ArrowDown: [0, -d] }
  const m = moves[e.key]
  if (!m) return
  e.preventDefault()
  emit('update', Math.max(0, Math.min(100, saturation + m[0])), Math.max(0, Math.min(100, value + m[1])), true)
}
</script>

<template>
  <div
    role="slider"
    tabindex="0"
    :aria-valuetext="`${Math.round(saturation)}%, ${Math.round(value)}%`"
    class="cv:relative cv:aspect-square cv:w-full cv:cursor-crosshair cv:touch-none cv:rounded-sm cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none"
    :style="{ backgroundColor: `hsl(${hue}, 100%, 50%)` }"
    data-part="color-sv"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @keydown="key"
  >
    <div class="cv:absolute cv:inset-0 cv:rounded-sm cv:bg-linear-to-r cv:from-white cv:to-transparent" />
    <div class="cv:absolute cv:inset-0 cv:rounded-sm cv:bg-linear-to-b cv:from-transparent cv:to-black" />
    <div class="cv:pointer-events-none cv:absolute cv:size-3.5 cv:-translate-1/2 cv:rounded-full cv:border-2 cv:border-white cv:shadow-[0_0_2px_rgba(0,0,0,0.6)]" :style="handle" />
  </div>
</template>
