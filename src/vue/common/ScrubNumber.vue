<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'

import { type Bounds, scrubClamp, scrubFormat, scrubStep } from '../../core/scrub'
import { cn } from '../cn'
import { localPoint } from './pointer'

const { step = 0.01, min, max, accepts, precision, label, unit, title, disabled = false, pxPerStep = 4, class: className } = defineProps<{
  step?: number
  min?: number
  max?: number
  accepts?: Bounds
  precision?: number
  label?: string
  unit?: string
  title?: string
  disabled?: boolean
  pxPerStep?: number
  class?: string
}>()
const modelValue = defineModel<number>({ required: true })
const emit = defineEmits<{ commit: [value: number] }>()

const range = computed(() => ({ step, min, max, precision }))
const root = useTemplateRef<HTMLDivElement>('root')
const input = useTemplateRef<HTMLInputElement>('input')
const editing = ref(false)
const draft = ref('')
const active = ref(false)
let drag: { x: number; v: number; moved: boolean; last: number } | null = null

const shown = computed(() => (editing.value ? draft.value : scrubFormat(modelValue.value, range.value)))
const fraction = computed(() => (min !== undefined && max !== undefined ? Math.max(0, Math.min(1, (modelValue.value - min) / (max - min || 1))) : null))

function set (v: number, final: boolean, bounds?: Bounds) {
  const n = scrubClamp(v, { ...range.value, ...bounds })
  if (n !== modelValue.value) modelValue.value = n
  if (final) emit('commit', n)
}

function down (e: PointerEvent) {
  if (editing.value || disabled || e.button !== 0) return
  e.preventDefault()
  root.value?.setPointerCapture(e.pointerId)
  drag = { x: localPoint(root.value!, e)[0], v: modelValue.value, moved: false, last: modelValue.value }
  active.value = true
}

function move (e: PointerEvent) {
  if (!drag || !root.value?.hasPointerCapture(e.pointerId)) return
  const dx = localPoint(root.value, e)[0] - drag.x
  if (!drag.moved && Math.abs(dx) < 3) return
  drag.moved = true
  drag.last = scrubClamp(drag.v + Math.round(dx / pxPerStep) * scrubStep(range.value, e), range.value)
  set(drag.last, false)
}

function up () {
  if (!drag) return
  const d = drag
  drag = null
  active.value = false
  if (d.moved) emit('commit', d.last)
  else startEdit()
}

function startEdit () {
  editing.value = true
  draft.value = scrubFormat(modelValue.value, range.value)
  void nextTick(() => { input.value?.focus(); input.value?.select() })
}

function endEdit (apply: boolean) {
  if (!editing.value) return
  const typed = draft.value.trim() !== scrubFormat(modelValue.value, range.value)
  const v = draft.value.trim() === '' ? NaN : Number(draft.value)
  editing.value = false
  if (apply && typed && Number.isFinite(v)) set(v, true, accepts)
}

function key (e: KeyboardEvent) {
  if (e.key === 'Enter') { e.preventDefault(); endEdit(true); input.value?.blur() }
  else if (e.key === 'Escape') { e.preventDefault(); endEdit(false); input.value?.blur() }
  else if (e.key === 'ArrowUp' || e.key === 'ArrowDown' || e.key === 'PageUp' || e.key === 'PageDown') {
    e.preventDefault()
    const dir = e.key === 'ArrowUp' || e.key === 'PageUp' ? 1 : -1
    const big = e.key.startsWith('Page') ? 10 : 1
    set(modelValue.value + dir * big * scrubStep(range.value, e), true)
    if (editing.value) draft.value = scrubFormat(modelValue.value, range.value)
  }
}

function wheel (e: WheelEvent) {
  if (!editing.value) return
  e.preventDefault()
  set(modelValue.value + (e.deltaY < 0 ? 1 : -1) * scrubStep(range.value, e), true)
  draft.value = scrubFormat(modelValue.value, range.value)
}
</script>

<template>
  <div
    ref="root"
    :title
    :class="cn(
      'cv:relative cv:flex cv:h-6 cv:min-w-14 cv:items-center cv:overflow-hidden cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:text-xs cv:text-foreground cv:hover:border-ring',
      editing ? 'cv:cursor-text cv:border-primary' : 'cv:cursor-ew-resize',
      active && 'cv:border-primary',
      disabled && 'cv:pointer-events-none cv:opacity-50',
      className,
    )"
    data-part="scrub-number"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @pointercancel="up"
    @wheel="wheel"
  >
    <span v-if="label" class="cv:pointer-events-none cv:pl-1.5 cv:text-muted-foreground">{{ label }}</span>
    <input
      ref="input"
      :value="shown"
      :readonly="!editing"
      :disabled
      :aria-label="title ?? label"
      role="spinbutton"
      :aria-valuenow="modelValue"
      :aria-valuemin="min"
      :aria-valuemax="max"
      inputmode="decimal"
      spellcheck="false"
      autocomplete="off"
      :class="cn('cv:size-full cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:px-1.5 cv:font-mono cv:tabular-nums cv:outline-none', editing ? 'cv:text-left' : 'cv:pointer-events-none cv:text-right')"
      @input="draft = ($event.target as HTMLInputElement).value"
      @focus="!editing && startEdit()"
      @blur="endEdit(true)"
      @keydown.stop="key"
    >
    <span v-if="unit" class="cv:pointer-events-none cv:pr-1.5 cv:text-muted-foreground">{{ unit }}</span>
    <span v-if="fraction !== null" class="cv:pointer-events-none cv:absolute cv:bottom-0 cv:left-0 cv:h-0.5 cv:bg-primary/70" :style="{ width: `${fraction * 100}%` }" />
  </div>
</template>
