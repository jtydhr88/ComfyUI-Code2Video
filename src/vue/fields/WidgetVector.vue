<script setup lang="ts">
import { computed, ref } from 'vue'

import { ANY } from '../../core/scrub'
import { readVector, writeVector } from '../../core/vector'
import Icon from '../common/Icon.vue'
import ScrubNumber from '../common/ScrubNumber.vue'
import { field, iconBtn, label } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import { useLabels } from './labels'
import PickPoint from './PickPoint.vue'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const { labelOf, unitOf } = useLabels()
const { labels, step = 0.01, min, max, unit, optional = false, start, atLeast } = host.spec as {
  labels: string[]; step?: number; min?: number; max?: number; unit?: string; optional?: boolean; start?: number[]; atLeast?: number
}
const pick = host.spec.pick === true

const text = computed(() => String(modelValue.value ?? ''))
const numbers = computed(() => readVector(text.value, labels.length))
const shown = computed(() => (numbers.value && !atLeast ? labels.map((_, i) => numbers.value![i] ?? 0) : numbers.value))
const draft = ref<string | null>(null)

function write (v: string, transient: boolean) {
  modelValue.value = v
  if (transient) host.preview()
  else host.commit()
}

function set (i: number, v: number, transient: boolean) {
  const next = [...shown.value!]
  next[i] = v
  write(writeVector(next, text.value || String(host.spec.default ?? '')), transient)
}

function commitText () {
  if (draft.value !== null && draft.value.trim() !== text.value) write(draft.value.trim(), false)
  draft.value = null
}
</script>

<template>
  <div :class="[field, 'cv:gap-1 cv:pr-1']" data-part="widget-c2v-vector" @pointerdown.stop>
    <span :class="[label, 'cv:mr-auto cv:min-w-12']" :title="host.label.value">{{ host.label.value }}</span>
    <template v-if="shown">
      <ScrubNumber
        v-for="(n, i) in shown"
        :key="i"
        class="cv:h-5 cv:min-w-0 cv:max-w-24 cv:flex-1"
        :model-value="n"
        :label="labels[i].length > 1 ? undefined : labels[i]"
        :title="labelOf({ name: labels[i] })"
        :unit="unit && unitOf({ name: '', type: 'number', unit })"
        :step
        :min
        :max
        :accepts="ANY"
        :disabled="host.linked.value"
        @update:model-value="set(i, $event, true)"
        @commit="set(i, $event, false)"
      />
    </template>
    <button v-else-if="!text" type="button" class="cv:cursor-pointer cv:border-0 cv:bg-transparent cv:text-xs cv:text-muted-foreground cv:hover:text-foreground" :disabled="host.linked.value" data-part="vector-set" @click="write((start ?? labels.map(() => 0)).join(', '), false)">
      {{ $t('vector.set') }}
    </button>
    <input
      v-else
      :value="draft ?? text"
      :readonly="host.linked.value"
      :aria-label="host.inputName"
      spellcheck="false"
      class="cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-right cv:font-mono cv:text-foreground cv:outline-none"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.stop
      @keydown.enter="($event.target as HTMLInputElement).blur()"
      @blur="commitText"
    >
    <PickPoint v-if="pick && shown" :value="[shown[0], shown[1]]" @pick="write(writeVector($event, text), false)" />
    <button v-if="optional && text" type="button" :class="[iconBtn, 'cv:w-5 cv:min-w-5']" :disabled="host.linked.value" :title="$t('vector.clear')" :aria-label="$t('vector.clear')" @click="write('', false)">
      <Icon name="close" />
    </button>
  </div>
</template>
