<script setup lang="ts">
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { type Contour, importPixels, parseSvgSnippet } from '../../core/path'
import Icon from '../common/Icon.vue'
import Tip from '../common/Tip.vue'
import { iconBtn } from '../common/ui'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ width: number; height: number; disabled?: boolean }>()
const { t } = useI18n()
const emit = defineEmits<{ import: [contours: Contour[]] }>()

const open = ref(false)
const text = ref('')
const x0 = ref(0)
const y0 = ref(0)
const w = ref(props.width)
const h = ref(props.height)
const error = ref('')

watch(open, (o) => {
  if (!o) return
  error.value = ''
  if (!parseSvgSnippet(text.value).box) { w.value = props.width; h.value = props.height }
})

watch(text, (t) => {
  const box = parseSvgSnippet(t).box
  if (!box) return
  ;[x0.value, y0.value, w.value, h.value] = box
})

function run () {
  try {
    const { d } = parseSvgSnippet(text.value)
    const c = importPixels(d, [x0.value, y0.value, Number(w.value), Number(h.value)])
    if (!c.length) throw new Error(t('pathEditor.noPath'))
    emit('import', c)
    open.value = false
  } catch (e) {
    error.value = (e as Error).message
  }
}
</script>

<template>
  <PopoverRoot v-model:open="open">
    <Tip :text="$t('pathEditor.pasteTitle')">
      <PopoverTrigger :disabled :class="iconBtn" :aria-label="$t('pathEditor.paste')" v-bind="$attrs">
        <Icon name="paste" />
      </PopoverTrigger>
    </Tip>
    <PopoverPortal>
      <PopoverContent
        side="bottom" align="end" :side-offset="6"
        class="cv:z-[10000] cv:flex cv:w-80 cv:flex-col cv:gap-2 cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-3 cv:text-xs cv:text-foreground cv:shadow-lg"
        @keydown.stop
        @pointerdown.stop
      >
        <div class="cv:text-muted-foreground">
          {{ $t('pathEditor.pasteHelp') }}
        </div>
        <textarea
          v-model="text"
          rows="5"
          spellcheck="false"
          placeholder="M 192 864 C 576 54, 1344 54, 1728 864"
          class="cv:w-full cv:resize-y cv:rounded-md cv:border cv:border-node-border cv:bg-input cv:p-1.5 cv:font-mono cv:text-xs cv:text-foreground cv:outline-none cv:focus:border-primary"
        />
        <div class="cv:flex cv:items-center cv:gap-2">
          <span class="cv:text-muted-foreground">{{ $t('pathEditor.artboard') }}</span>
          <input v-model.number="w" type="number" min="1" class="cv:h-6 cv:w-20 cv:rounded-md cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:text-foreground cv:outline-none" :aria-label="$t('pathEditor.artboardWidth')">
          <span class="cv:text-muted-foreground">×</span>
          <input v-model.number="h" type="number" min="1" class="cv:h-6 cv:w-20 cv:rounded-md cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:text-foreground cv:outline-none" :aria-label="$t('pathEditor.artboardHeight')">
          <span class="cv:flex-1" />
          <button type="button" class="cv:h-6 cv:cursor-pointer cv:rounded-md cv:bg-primary cv:px-3 cv:text-primary-foreground" @click="run">
            {{ $t('pathEditor.import') }}
          </button>
        </div>
        <div v-if="error" class="cv:text-destructive">
          {{ error }}
        </div>
        <PopoverArrow class="cv:fill-popover" />
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
