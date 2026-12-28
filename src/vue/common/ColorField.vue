<script setup lang="ts">
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { ref } from 'vue'

import { parseColor } from '../../core/values'
import { CHECKER } from '../fill/checker'
import ColorPanel from './ColorPanel.vue'

const { modelValue, disabled = false } = defineProps<{ modelValue: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string]; commit: [value: string] }>()
const draft = ref<string | null>(null)
const bad = ref(false)

function commitText () {
  if (draft.value === null) return
  const t = draft.value.trim()
  draft.value = null
  bad.value = !!t && !parseColor(t)
  if (bad.value || t === modelValue) return
  emit('update:modelValue', t)
  emit('commit', t)
}
</script>

<template>
  <div class="cv:flex cv:min-w-0 cv:items-center cv:gap-1" data-part="color-field">
    <PopoverRoot>
      <PopoverTrigger
        :disabled
        class="cv:size-6 cv:shrink-0 cv:cursor-pointer cv:rounded-sm cv:border cv:border-node-border cv:p-0 cv:hover:border-ring cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none"
        :style="{ backgroundImage: `linear-gradient(${modelValue}, ${modelValue}), ${CHECKER}`, backgroundSize: 'auto, 8px 8px' }"
        :aria-label="$t('color.pick')"
        data-part="color-swatch"
      />
      <PopoverPortal>
        <PopoverContent
          side="bottom"
          align="start"
          :side-offset="6"
          class="cv:z-[10001] cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg"
          @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
          @pointerdown.stop
        >
          <ColorPanel :model-value="modelValue" @update:model-value="emit('update:modelValue', $event)" @commit="emit('commit', $event)" />
          <PopoverArrow class="cv:fill-popover" />
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
    <input
      :value="draft ?? modelValue"
      :disabled
      spellcheck="false"
      :aria-label="$t('color.hex')"
      :aria-invalid="bad"
      :class="['cv:h-6 cv:w-[84px] cv:min-w-0 cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:font-mono cv:text-xs cv:text-foreground cv:outline-none cv:focus:border-primary', bad && 'cv:border-destructive']"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.stop
      @keydown.enter="commitText"
      @blur="commitText"
    >
  </div>
</template>
