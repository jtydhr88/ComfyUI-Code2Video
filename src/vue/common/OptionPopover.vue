<script setup lang="ts" generic="T extends string">
import { ListboxContent, ListboxFilter, ListboxItem, ListboxRoot, ListboxVirtualizer, PopoverAnchor, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref } from 'vue'

import { cn } from '../cn'
import Icon from './Icon.vue'
import { iconBtn, input } from './ui'

const { options, labels = {}, chosen, disabled = false, title, empty, loading = false, keepOpen = false } = defineProps<{
  options: readonly string[]
  labels?: Record<string, string>
  chosen: (o: string) => boolean
  disabled?: boolean
  title: string
  empty: string
  loading?: boolean
  keepOpen?: boolean
}>()
const emit = defineEmits<{ open: []; pick: [value: string] }>()
defineSlots<{ default: () => unknown; option?: (p: { option: string }) => unknown }>()

const open = ref(false)
const search = ref('')
const shown = computed(() => {
  const words = search.value.toLowerCase().split(/\s+/)
  return options.filter((o) => words.every((w) => `${labels[o] ?? ''} ${o}`.toLowerCase().includes(w)))
})

function onOpen (now: boolean) {
  open.value = now
  if (!now) return
  search.value = ''
  emit('open')
}

function pick (o: string) {
  emit('pick', o)
  if (!keepOpen) open.value = false
}
</script>

<template>
  <PopoverRoot :open @update:open="onOpen">
    <PopoverAnchor class="cv:flex cv:h-full cv:min-w-0 cv:flex-1 cv:items-center cv:gap-2">
      <slot />
      <PopoverTrigger :disabled :class="iconBtn" :aria-label="title" :title data-part="option-list">
        <Icon name="chevron" class="cv:rotate-90" />
      </PopoverTrigger>
    </PopoverAnchor>
    <PopoverPortal>
      <PopoverContent
        side="bottom"
        align="end"
        :side-offset="6"
        :collision-padding="8"
        class="cv:z-[10000] cv:w-80 cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-2 cv:shadow-lg"
        @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
        @pointerdown.stop
        @wheel.stop
      >
        <ListboxRoot :model-value="shown.find(chosen)" selection-behavior="replace">
          <ListboxFilter v-model="search" auto-focus :placeholder="$t('pick.search')" :aria-label="$t('pick.search')" :class="cn(input, 'cv:mb-1.5 cv:w-full')" />
          <p v-if="!shown.length" class="cv:m-0 cv:px-2 cv:py-1 cv:text-xs cv:text-muted-foreground">{{ loading ? $t('pick.loading') : empty }}</p>
          <ListboxContent class="cv:max-h-64 cv:overflow-auto cv:[scrollbar-width:thin]" data-part="options">
            <ListboxVirtualizer v-slot="{ option }" :options="shown" :estimate-size="28" :text-content="(o) => labels[o] ?? o">
              <ListboxItem
                :value="option"
                class="cv:flex cv:h-7 cv:w-full cv:cursor-pointer cv:items-center cv:gap-2 cv:rounded-sm cv:px-2 cv:text-xs cv:text-foreground cv:outline-none cv:data-[highlighted]:bg-accent"
                :title="option"
                @select.prevent="pick(option)"
              >
                <slot name="option" :option>
                  <span class="cv:min-w-0 cv:flex-1 cv:truncate">{{ labels[option] ?? option }}</span>
                  <span v-if="labels[option] && labels[option] !== option" class="cv:max-w-2/5 cv:shrink-0 cv:truncate cv:text-muted-foreground">{{ option }}</span>
                </slot>
                <span v-if="chosen(option)" class="cv:text-primary">✓</span>
              </ListboxItem>
            </ListboxVirtualizer>
          </ListboxContent>
        </ListboxRoot>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
