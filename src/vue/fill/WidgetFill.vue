<script setup lang="ts">
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref } from 'vue'

import { fillSummary } from '../../core/fillEdit'
import { fillCss, parseFill } from '../../core/gradient'
import ColorPanel from '../common/ColorPanel.vue'
import { field, label } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import { CHECKER } from './checker'
import FillEditor from './FillEditor.vue'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const solid = host.spec.solid === true
const open = ref(false)
const draft = ref<string | null>(null)

const text = computed(() => String(modelValue.value ?? ''))
const fill = computed(() => parseFill(text.value))
const summary = computed(() => fillSummary(fill.value))
const swatch = computed(() => {
  const shown = parseFill(text.value.replace(/\{\{\s*([\w.-]+)\s*\}\}/g, (ref, name) => String(host.param(name) ?? ref)))
  const css = fillCss(shown)
  return { backgroundImage: `${shown.kind === 'gradient' ? css : `linear-gradient(${css}, ${css})`}, ${CHECKER}`, backgroundSize: 'auto, 8px 8px' }
})

function onChange (v: string, transient: boolean) {
  modelValue.value = v
  if (transient) host.preview()
  else host.commit()
}

function commitDraft () {
  if (draft.value === null) return
  const v = draft.value.trim()
  draft.value = null
  if (v !== text.value) onChange(v, false)
}
</script>

<template>
  <div :class="[field, 'cv:gap-2 cv:pr-3']" data-part="widget-c2v-fill">
    <span :class="[label, 'cv:shrink-0']">{{ host.label.value }}</span>
    <PopoverRoot v-model:open="open">
      <PopoverTrigger
        :disabled="host.linked.value"
        class="cv:h-[18px] cv:w-[46px] cv:shrink-0 cv:cursor-pointer cv:rounded-sm cv:border cv:border-node-border cv:p-0 cv:hover:border-ring cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none cv:disabled:cursor-default cv:disabled:opacity-40"
        :style="swatch"
        :aria-label="$t(solid ? 'fill.editColor' : 'fill.edit', { name: host.label.value })"
        :title="$t(solid ? 'fill.editColor' : 'fill.edit', { name: host.label.value })"
        data-part="fill-swatch"
      />
      <PopoverPortal>
        <PopoverContent
          side="bottom"
          align="start"
          :side-offset="6"
          class="cv:z-[10000] cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg"
          @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
          @pointerdown.stop
          @wheel.stop
        >
          <ColorPanel v-if="solid" :model-value="fill.kind === 'solid' && text || '#ffffff'" @update:model-value="onChange($event, true)" @commit="onChange($event, false)" />
          <FillEditor v-else :value="text" @change="onChange" />
          <PopoverArrow class="cv:fill-popover" />
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
    <span v-if="!solid && summary.kind !== 'solid'" class="cv:min-w-0 cv:flex-1 cv:truncate cv:text-muted-foreground" data-part="fill-summary">
      {{ $t('fill.summary', { kind: $t(`fill.${summary.kind}`), n: summary.stops }) }}
    </span>
    <input
      v-else
      :value="draft ?? text"
      :readonly="host.linked.value"
      :placeholder="$t('fill.none')"
      :aria-label="host.inputName"
      spellcheck="false"
      class="cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-right cv:font-mono cv:text-foreground cv:outline-none cv:placeholder:text-muted-foreground"
      data-part="fill-text"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.stop
      @keydown.enter="($event.target as HTMLInputElement).blur()"
      @keydown.esc="draft = null; ($event.target as HTMLInputElement).blur()"
      @blur="commitDraft"
      @pointerdown.capture.stop
    >
  </div>
</template>
