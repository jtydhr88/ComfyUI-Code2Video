<script setup lang="ts">
import { computed, ref } from 'vue'

import { type Choice, splitList, toggled } from '../../core/choices'
import OptionPopover from './OptionPopover.vue'

const { value, load, fixed, many = false, disabled = false, name, placeholder = '' } = defineProps<{
  value: string
  load?: () => Promise<Choice[]>
  fixed?: readonly string[]
  many?: boolean
  disabled?: boolean
  name: string
  placeholder?: string
}>()
const emit = defineEmits<{ change: [value: string] }>()

const found = ref<Choice[]>([])
const loading = ref(false)
const draft = ref<string | null>(null)
const options = computed(() => fixed ?? found.value.map((c) => c.value))
const labels = computed(() => Object.fromEntries(found.value.filter((c) => c.label).map((c) => [c.value, c.label!])))

async function refresh () {
  if (!load) return
  loading.value = true
  found.value = await load().finally(() => { loading.value = false })
}
if (!fixed) void refresh()

function pick (o: string) {
  emit('change', many ? toggled(value, o) : o)
}

function commit () {
  if (draft.value === null) return
  const t = draft.value.trim()
  draft.value = null
  if (t !== value) emit('change', t)
}
</script>

<template>
  <div class="cv:flex cv:h-6 cv:min-w-0 cv:items-center" data-part="pick">
    <OptionPopover
      :options
      :labels
      :chosen="(o) => (many ? splitList(value).includes(o) : o === value)"
      :disabled
      :loading
      :keep-open="many"
      :title="$t('pick.list', { name })"
      :empty="$t('pick.empty')"
      @open="refresh"
      @pick="pick"
    >
      <input
        :value="draft ?? (labels[value] || value)"
        :readonly="disabled || !!fixed"
        :placeholder
        :title="value"
        :aria-label="name"
        spellcheck="false"
        class="cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-right cv:text-xs cv:text-ellipsis cv:text-foreground cv:outline-none cv:placeholder:text-muted-foreground"
        data-part="pick-text"
        @focus="!fixed && !disabled && (draft = value)"
        @input="draft = ($event.target as HTMLInputElement).value"
        @keydown.stop
        @keydown.enter="($event.target as HTMLInputElement).blur()"
        @keydown.esc="draft = null; ($event.target as HTMLInputElement).blur()"
        @blur="commit"
        @pointerdown.capture.stop
      >
    </OptionPopover>
  </div>
</template>
