<script setup lang="ts">
import { computed } from 'vue'

import { fractionPoint } from './pointer'

const { type, modelValue, max, color = '#ffffff' } = defineProps<{ type: 'hue' | 'alpha'; modelValue: number; max: number; color?: string }>()
const emit = defineEmits<{ update: [value: number, final: boolean] }>()

const HUE = 'linear-gradient(to right, #f00 0%, #ff0 17%, #0f0 33%, #0ff 50%, #00f 67%, #f0f 83%, #f00 100%)'
const track = computed(() => (type === 'hue'
  ? { background: HUE }
  : { backgroundImage: `linear-gradient(to right, transparent, ${color}), repeating-conic-gradient(#808080 0% 25%, transparent 0% 50%)`, backgroundSize: 'auto, 8px 8px' }))

function fromPointer (e: PointerEvent, final: boolean) {
  emit('update', Math.round(Math.max(0, Math.min(1, fractionPoint(e.currentTarget as HTMLElement, e)[0])) * max), final)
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
  const d = (e.shiftKey ? 10 : 1) * (e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -1 : 0)
  if (!d) return
  e.preventDefault()
  emit('update', Math.max(0, Math.min(max, Math.round(modelValue) + d)), true)
}
</script>

<template>
  <div
    role="slider"
    tabindex="0"
    :aria-valuemin="0"
    :aria-valuemax="max"
    :aria-valuenow="Math.round(modelValue)"
    class="cv:relative cv:h-4 cv:cursor-pointer cv:touch-none cv:rounded-full cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none"
    :style="track"
    :data-part="`color-${type}`"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @keydown="key"
  >
    <div
      class="cv:pointer-events-none cv:absolute cv:top-0 cv:aspect-square cv:h-full cv:-translate-x-1/2 cv:rounded-full cv:border-2 cv:border-white cv:shadow-[0_0_2px_rgba(0,0,0,0.6)]"
      :style="{ left: `${(modelValue / max) * 100}%` }"
    />
  </div>
</template>
