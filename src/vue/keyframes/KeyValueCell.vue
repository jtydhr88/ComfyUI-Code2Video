<script setup lang="ts">
import { computed, ref } from 'vue'

import { jsonText, type KeyValue, parseKeyValue } from '../../core/keyframes'
import { stepForValue } from '../../core/scrub'
import { isColor } from '../../core/values'
import ColorField from '../common/ColorField.vue'
import ScrubNumber from '../common/ScrubNumber.vue'

const { value, disabled = false } = defineProps<{ value: KeyValue; disabled?: boolean }>()
const emit = defineEmits<{ change: [value: KeyValue, transient: boolean] }>()

const draft = ref<string | null>(null)
const bad = ref(false)

const kind = computed(() => {
  if (typeof value === 'number') return 'number'
  if (Array.isArray(value) && value.length > 0 && value.length <= 4 && value.every((x) => typeof x === 'number')) return 'vector'
  if (typeof value === 'string' && isColor(value)) return 'color'
  return 'text'
})
const text = computed(() => (typeof value === 'string' ? value : jsonText(value)))

function setComp (j: number, v: number, transient: boolean) {
  const arr = [...(value as number[])]
  arr[j] = v
  emit('change', arr, transient)
}

function commitText () {
  if (draft.value === null) return
  try {
    const v = parseKeyValue(draft.value)
    bad.value = false
    draft.value = null
    emit('change', v, false)
  } catch { bad.value = true }
}
</script>

<template>
  <div class="cv:flex cv:min-w-0 cv:gap-1" data-part="key-value">
    <ScrubNumber
      v-if="kind === 'number'"
      :model-value="value as number"
      :step="stepForValue(value as number)"
      :disabled
      :title="$t('keys.value')"
      class="cv:min-w-0 cv:flex-1"
      @update:model-value="emit('change', $event, true)"
      @commit="emit('change', $event, false)"
    />
    <template v-else-if="kind === 'vector'">
      <ScrubNumber
        v-for="(x, j) in (value as number[])"
        :key="j"
        :model-value="x"
        :step="stepForValue(x)"
        :label="'xyzw'[j]"
        :disabled
        class="cv:min-w-0 cv:flex-1"
        @update:model-value="setComp(j, $event, true)"
        @commit="setComp(j, $event, false)"
      />
    </template>
    <ColorField
      v-else-if="kind === 'color'"
      :model-value="value as string"
      :disabled
      @update:model-value="emit('change', $event, true)"
      @commit="emit('change', $event, false)"
    />
    <input
      v-else
      :value="draft ?? text"
      :disabled
      spellcheck="false"
      :aria-label="$t('keys.value')"
      :aria-invalid="bad"
      :class="['cv:h-6 cv:w-full cv:min-w-0 cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:font-mono cv:text-xs cv:text-foreground cv:outline-none cv:focus:border-primary', bad && 'cv:border-destructive']"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.stop
      @keydown.enter="($event.target as HTMLInputElement).blur()"
      @blur="commitText"
    >
  </div>
</template>
