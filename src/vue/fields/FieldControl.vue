<script setup lang="ts">
import { SwitchRoot, SwitchThumb } from 'reka-ui'
import { computed, ref } from 'vue'

import { chosenOption, type Field, fits, type Row, stepOf, typeOf, VECTOR } from '../../core/fields'
import { cn } from '../cn'
import ColorField from '../common/ColorField.vue'
import PickInput from '../common/PickInput.vue'
import ScrubNumber from '../common/ScrubNumber.vue'
import { useWidgetHost } from '../widgetHost'
import { useLabels } from './labels'
import MapField from './MapField.vue'
import RecordFields from './RecordFields.vue'

const { field, value, row = {}, disabled = false, name } = defineProps<{ field: Field; value: unknown; row?: Row; disabled?: boolean; name: string }>()
const emit = defineEmits<{ change: [value: unknown, transient: boolean] }>()
const host = useWidgetHost()
const { unitOf } = useLabels()

const type = computed(() => (field.type === 'any' ? typeOf(value) : value === undefined || fits(field.type, value) ? field.type : 'json'))
const numbers = computed(() => (type.value === 'xyz' ? ['x', 'y', 'z'].map((k) => (value as Record<string, number> | undefined)?.[k] ?? 0)
  : (value as number[] | undefined) ?? Array<number>(VECTOR[type.value] ?? 0).fill(0)))
const text = computed(() => (value === undefined ? '' : typeof value === 'string' && type.value !== 'json' ? value : JSON.stringify(value)))
const lines = computed(() => (type.value === 'text' || field.type === 'json' || type.value === 'string' && (text.value.includes('\n') || text.value.length > 48) || ['json', 'curve', 'matrix'].includes(type.value) && text.value.length > 28
  ? Math.min(6, Math.max(2, text.value.split('\n').length)) : 1))
const listed = computed(() => !!field.options && (type.value === 'enum' || type.value === 'number' || type.value === 'int'))
const plain = computed(() => type.value === 'string' || type.value === 'text')
const draft = ref<string | null>(null)
const bad = ref(false)
const box = 'cv:min-w-0 cv:flex-1 cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:text-xs cv:text-foreground cv:outline-none cv:focus:border-primary cv:disabled:opacity-50'

function component (i: number, v: number, transient: boolean) {
  const next = [...numbers.value]
  next[i] = v
  emit('change', type.value === 'xyz' ? { x: next[0], y: next[1], z: next[2] } : next, transient)
}

function typing (e: Event) {
  draft.value = (e.target as HTMLInputElement).value
  if (plain.value) emit('change', draft.value, true)
}

function commit () {
  if (draft.value === null) return
  const t = draft.value
  if (plain.value) emit('change', t, false)
  else if (t !== text.value) {
    try {
      emit('change', JSON.parse(t), false)
    } catch {
      bad.value = true
      return
    }
  }
  bad.value = false
  draft.value = null
}
</script>

<template>
  <PickInput v-if="listed" :class="box" :value="text" :fixed="field.options!.map(String)" :name :disabled @change="emit('change', chosenOption(field, $event), false)" />
  <ColorField v-else-if="type === 'color'" class="cv:flex-1" :model-value="text" :disabled @update:model-value="emit('change', $event, true)" @commit="emit('change', $event, false)" />
  <SwitchRoot
    v-else-if="type === 'bool'"
    :model-value="value === true"
    :disabled
    :aria-label="name"
    class="cv:relative cv:h-4 cv:w-7 cv:shrink-0 cv:cursor-pointer cv:rounded-full cv:border-none cv:bg-node-border cv:p-0 cv:transition-colors cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:disabled:opacity-50 cv:data-[state=checked]:bg-primary"
    @update:model-value="emit('change', $event, false)"
  >
    <SwitchThumb class="cv:block cv:size-3 cv:translate-x-0.5 cv:rounded-full cv:bg-primary-foreground cv:transition-transform cv:data-[state=checked]:translate-x-3.5" />
  </SwitchRoot>
  <ScrubNumber
    v-else-if="type === 'number' || type === 'int'"
    class="cv:flex-1"
    :model-value="(value as number | undefined) ?? 0"
    :min="field.min"
    :max="field.max"
    :accepts="field.accepts"
    :step="stepOf(field)"
    :precision="type === 'int' ? 0 : undefined"
    :unit="unitOf(field)"
    :title="name"
    :disabled
    @update:model-value="emit('change', $event, true)"
    @commit="emit('change', $event, false)"
  />
  <div v-else-if="VECTOR[type] || type === 'xyz'" class="cv:flex cv:min-w-0 cv:flex-1 cv:gap-1">
    <ScrubNumber
      v-for="(n, i) in numbers"
      :key="i"
      class="cv:min-w-0 cv:flex-1"
      :model-value="n"
      :min="field.min"
      :max="field.max"
      :accepts="field.accepts"
      :step="stepOf(field)"
      :label="field.labels?.[i] ?? 'xyzw'[i]"
      :title="`${name} ${field.labels?.[i] ?? 'xyzw'[i]}`"
      :disabled
      @update:model-value="component(i, $event, true)"
      @commit="component(i, $event, false)"
    />
  </div>
  <PickInput
    v-else-if="type === 'pick'"
    :class="box"
    :value="text"
    :load="field.options ? async () => field.options!.map((o) => ({ value: String(o) })) : () => host.choices(field.source!, row)"
    :name
    :disabled
    @change="emit('change', $event, false)"
  />
  <MapField v-else-if="type === 'map'" :field :value="(value as Row | undefined) ?? {}" :row :name :disabled @change="(v, tr) => emit('change', v, tr)" />
  <div v-else-if="type === 'form'" class="cv:flex cv:min-w-0 cv:flex-1 cv:flex-col cv:gap-1.5">
    <p v-if="!host.fields(field.source!, row).length" class="cv:m-0 cv:text-muted-foreground">{{ $t('field.none') }}</p>
    <RecordFields :fields="host.fields(field.source!, row)" :value="(value as Row | undefined) ?? {}" :disabled @change="(v, tr) => emit('change', v, tr)" />
  </div>
  <textarea
    v-else-if="lines > 1"
    :value="draft ?? text"
    :disabled
    :rows="lines"
    spellcheck="false"
    :aria-label="name"
    :aria-invalid="bad"
    :class="cn(box, 'cv:resize-none cv:py-1', !plain && 'cv:font-mono', bad && 'cv:border-destructive')"
    @input="typing"
    @blur="commit"
  />
  <input
    v-else
    :value="draft ?? text"
    :disabled
    spellcheck="false"
    :aria-label="name"
    :aria-invalid="bad"
    :class="cn(box, 'cv:h-6', !plain && 'cv:font-mono', bad && 'cv:border-destructive')"
    @input="typing"
    @keydown.enter="($event.target as HTMLInputElement).blur()"
    @blur="commit"
  >
</template>
