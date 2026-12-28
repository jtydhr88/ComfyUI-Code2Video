<script setup lang="ts">
import { PopoverArrow, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { ref } from 'vue'

import { type Easing, easingLabel } from '../../core/easing'
import EaseEditor from '../easing/EaseEditor.vue'
import EaseIcon from '../easing/EaseIcon.vue'

const { easing, defaultEasing, last = false, disabled = false } = defineProps<{ easing: Easing | undefined; defaultEasing: Easing | null; last?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ change: [easing: Easing | undefined, transient: boolean] }>()
const open = ref(false)

function useDefault () {
  emit('change', undefined, false)
  open.value = false
}
</script>

<template>
  <span
    v-if="last"
    class="cv:flex cv:h-6 cv:items-center cv:justify-center cv:rounded-sm cv:border cv:border-dashed cv:border-node-border cv:text-muted-foreground"
    :title="$t('keys.lastEasing')"
  >—</span>
  <PopoverRoot v-else v-model:open="open">
    <PopoverTrigger
      :disabled
      :class="['cv:flex cv:h-6 cv:min-w-0 cv:cursor-pointer cv:items-center cv:gap-1.5 cv:overflow-hidden cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:font-mono cv:text-xs cv:hover:border-ring cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none', easing === undefined ? 'cv:text-muted-foreground cv:italic' : 'cv:text-foreground']"
      :title="easing === undefined ? $t('keys.defaultEasingTitle') : $t('keys.easingTitle')"
      data-part="key-ease"
    >
      <EaseIcon :value="easing ?? defaultEasing" class="cv:h-4 cv:w-[22px]" />
      <span class="cv:truncate">{{ easing === undefined ? (defaultEasing ? easingLabel(defaultEasing) : $t('keys.default')) : easingLabel(easing) }}</span>
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent
        side="bottom"
        align="end"
        :side-offset="6"
        class="cv:z-[10000] cv:flex cv:flex-col cv:gap-2 cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg"
        @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
        @pointerdown.stop
        @wheel.stop
      >
        <EaseEditor :value="easing ?? null" :default-label="$t('keys.default')" @change="(e, tr) => emit('change', e, tr)">
          <button
            type="button"
            class="cv:mt-auto cv:inline-flex cv:h-6 cv:cursor-pointer cv:items-center cv:self-start cv:rounded-sm cv:px-2 cv:text-xs cv:text-node-foreground cv:hover:bg-accent"
            :title="$t('keys.useDefaultTitle')"
            data-part="key-ease-default"
            @click="useDefault"
          >
            {{ $t('keys.useDefault') }}
          </button>
        </EaseEditor>
        <PopoverArrow class="cv:fill-popover" />
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
