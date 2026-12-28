<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'

import { type Gradient, gradientCss } from '../../core/gradient'
import { fractionPoint, localPoint } from '../common/pointer'
import { CHECKER } from './checker'

const { gradient, selected } = defineProps<{ gradient: Gradient; selected: number }>()
const emit = defineEmits<{
  select: [index: number]
  move: [index: number, offset: number]
  release: [index: number, moved: boolean, remove: boolean]
  add: [offset: number]
}>()

const bar = useTemplateRef<HTMLDivElement>('bar')
const removing = ref(-1)
let drag: { i: number; moved: boolean } | null = null

const strip = computed(() => ({ backgroundImage: `${gradientCss(gradient, true)}, ${CHECKER}`, backgroundSize: 'auto, 8px 8px' }))

function offsetAt (e: MouseEvent): number {
  return Math.min(1, Math.max(0, fractionPoint(bar.value!, e)[0]))
}

function down (e: PointerEvent, i: number) {
  e.preventDefault()
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  ;(e.currentTarget as HTMLElement).focus({ preventScroll: true })
  drag = { i, moved: false }
  emit('select', i)
}

function move (e: PointerEvent) {
  if (!drag || !(e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) return
  drag.moved = true
  removing.value = gradient.stops.length > 2 && localPoint(bar.value!, e)[1] > bar.value!.offsetHeight + 30 ? drag.i : -1
  emit('move', drag.i, Math.round(offsetAt(e) * 1000) / 1000)
}

function up () {
  if (!drag) return
  const d = drag
  drag = null
  const remove = removing.value === d.i
  removing.value = -1
  emit('release', d.i, d.moved, remove)
}

function dbl (e: MouseEvent) {
  if ((e.target as HTMLElement).closest('[data-part="gradient-stop"]')) return
  emit('add', offsetAt(e))
}

function key (e: KeyboardEvent, i: number) {
  const d = (e.shiftKey ? 0.1 : 0.01) * (e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0)
  if (!d) return
  e.preventDefault()
  emit('select', i)
  emit('move', i, Math.round(Math.min(1, Math.max(0, gradient.stops[i].offset + d)) * 1000) / 1000)
  emit('release', i, true, false)
}
</script>

<template>
  <div
    ref="bar"
    class="cv:relative cv:mx-[7px] cv:h-[34px] cv:cursor-copy cv:touch-none"
    :title="$t('fill.barTitle')"
    data-part="gradient-bar"
    @dblclick="dbl"
  >
    <div class="cv:absolute cv:inset-x-0 cv:top-0 cv:h-[18px] cv:rounded-sm cv:border cv:border-node-border" :style="strip" />
    <button
      v-for="(st, i) in gradient.stops"
      :key="i"
      type="button"
      :class="['cv:absolute cv:top-3.5 cv:-ml-[7px] cv:h-[18px] cv:w-3.5 cv:cursor-grab cv:p-0 cv:outline-none', removing === i && 'cv:opacity-30']"
      :style="{ left: `${st.offset * 100}%` }"
      :title="$t('fill.stopTitle')"
      :aria-label="$t('fill.stopLabel', { n: i + 1, at: Math.round(st.offset * 100) })"
      :aria-pressed="i === selected"
      data-part="gradient-stop"
      @pointerdown="down($event, i)"
      @pointermove="move"
      @pointerup="up"
      @pointercancel="up"
      @keydown="key($event, i)"
    >
      <span class="cv:absolute cv:top-0 cv:left-[3px] cv:border-x-4 cv:border-b-4 cv:border-x-transparent cv:border-b-foreground" />
      <span
        :class="['cv:absolute cv:top-1 cv:left-px cv:size-3 cv:rounded-[3px] cv:border-2 cv:border-popover', i === selected ? 'cv:ring-2 cv:ring-primary' : 'cv:ring-1 cv:ring-node-border']"
        :style="{ background: st.color }"
      />
    </button>
  </div>
</template>
