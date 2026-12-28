<script setup lang="ts">
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref } from 'vue'

import { type Easing, EASINGS } from '../../core/easing'
import { comboEasing, isEasingName, writeCombo } from '../../core/easeEdit'
import { field } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import EaseEditor from './EaseEditor.vue'
import EaseIcon from './EaseIcon.vue'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const customName = typeof host.spec.easingCustom === 'string' ? host.spec.easingCustom : null
const custom = host.sibling<string>(customName ?? '')
const options = (Array.isArray(host.spec.options) ? host.spec.options : EASINGS).map(String)
const open = ref(false)

const typed = computed(() => (options.includes(String(modelValue.value ?? '')) ? '' : String(modelValue.value ?? '').trim()))
const customText = computed(() => (customName ? String(custom.value ?? '').trim() : typed.value))
const current = computed(() => comboEasing(String(modelValue.value ?? ''), customText.value))
const label = computed(() => customText.value || String(modelValue.value ?? ''))
const index = computed(() => options.indexOf(String(modelValue.value ?? '')))

function onChange (e: Easing, transient: boolean) {
  const w = writeCombo(e, options)
  if (!customName && w.combo === undefined) return
  if (customName && custom.value !== w.custom) custom.value = w.custom
  if (w.combo !== undefined) modelValue.value = w.combo
  if (transient) host.preview()
  else host.commit()
}

function stepOption (d: number) {
  if (!options.length) return
  modelValue.value = options[(Math.max(0, index.value) + d + options.length) % options.length]
  if (customName && custom.value) custom.value = ''
  host.commit()
}

const arrow = 'cv:flex cv:h-full cv:w-6 cv:shrink-0 cv:cursor-pointer cv:items-center cv:justify-center cv:text-muted-foreground cv:hover:text-foreground cv:disabled:cursor-default cv:disabled:opacity-40'
</script>

<template>
  <div :class="[field, 'cv:overflow-hidden']" data-part="widget-c2v-easing" @pointerdown.stop>
    <button type="button" :class="arrow" :disabled="host.linked.value" :aria-label="$t('easing.previous')" @click="stepOption(-1)">‹</button>
    <span class="cv:shrink-0 cv:truncate cv:pl-1 cv:select-none">{{ host.label.value }}</span>
    <PopoverRoot v-model:open="open">
      <PopoverTrigger
        :disabled="host.linked.value"
        class="cv:ml-auto cv:flex cv:h-full cv:min-w-0 cv:cursor-pointer cv:items-center cv:gap-2 cv:px-2 cv:text-foreground cv:hover:bg-accent/40 cv:focus-visible:outline-none cv:disabled:cursor-default cv:disabled:opacity-50"
        :title="$t('easing.open', { name: host.label.value })"
        data-part="easing-trigger"
      >
        <EaseIcon :value="current" class="cv:h-[18px] cv:w-[34px] cv:text-muted-foreground" />
        <span :class="['cv:truncate', !isEasingName(label) && !customText && 'cv:text-muted-foreground']" data-part="easing-label">{{ label }}</span>
      </PopoverTrigger>
      <PopoverPortal>
        <PopoverContent
          side="bottom"
          align="end"
          :side-offset="6"
          class="cv:z-[10000] cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg"
          @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
          @pointerdown.stop
          @wheel.stop
        >
          <EaseEditor :value="current" :presets="options" :parametric="!!customName" :default-label="String(modelValue ?? '')" @change="onChange" />
          <PopoverArrow class="cv:fill-popover" />
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
    <button type="button" :class="arrow" :disabled="host.linked.value" :aria-label="$t('easing.next')" @click="stepOption(1)">›</button>
  </div>
</template>
