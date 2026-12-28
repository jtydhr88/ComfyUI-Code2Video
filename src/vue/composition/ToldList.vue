<script setup lang="ts">
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed } from 'vue'

import type { Told } from '../../core/types'

const { notes } = defineProps<{ notes: Told[] }>()
const emit = defineEmits<{ go: [node: string] }>()
const warned = computed(() => notes.some((n) => n.level === 'warning'))
</script>

<template>
  <PopoverRoot>
    <PopoverTrigger
      :class="['cv:cursor-pointer cv:rounded-full cv:border-0 cv:px-2 cv:py-0.5 cv:text-xs', warned ? 'cv:bg-warning cv:text-background' : 'cv:bg-popover/80 cv:text-foreground']"
      data-part="told"
      @pointerdown.stop
    >
      {{ $t('composition.notes', { n: notes.length }, notes.length) }}
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent side="bottom" align="start" :side-offset="6" class="cv:z-[10000] cv:flex cv:max-h-80 cv:w-96 cv:flex-col cv:gap-1 cv:overflow-auto cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg" @pointerdown.stop @wheel.stop>
        <button
          v-for="(n, i) in notes"
          :key="i"
          type="button"
          :disabled="!n.node"
          class="cv:rounded-sm cv:border-0 cv:bg-transparent cv:px-2 cv:py-1.5 cv:text-left cv:text-xs cv:text-foreground cv:enabled:cursor-pointer cv:enabled:hover:bg-accent"
          @click="emit('go', n.node!)"
        >
          {{ n.text }}
        </button>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
