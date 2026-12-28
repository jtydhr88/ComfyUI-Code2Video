<script setup lang="ts">
import { computed } from 'vue'

import { type Easing, EASING_GROUPS } from '../../core/easing'
import EaseIcon from './EaseIcon.vue'

const { value, allowed } = defineProps<{ value: Easing | null; allowed?: string[] }>()
const emit = defineEmits<{ pick: [name: string] }>()

const ok = (n: string) => !allowed || allowed.includes(n)
const basic = computed(() => EASING_GROUPS[0].names.filter(ok))
const rows = computed(() => EASING_GROUPS.slice(1)
  .map((g) => ({ label: g.label, names: ['In', 'Out', 'InOut'].map((d) => `ease${d}${g.label}`).map((n) => (ok(n) ? n : null)) }))
  .filter((r) => r.names.some(Boolean)))
const extra = computed(() => (allowed ?? []).filter((n) => !EASING_GROUPS.some((g) => g.names.includes(n))))

const btn = 'cv:flex cv:cursor-pointer cv:items-center cv:justify-center cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:p-0.5 cv:text-foreground cv:hover:border-ring cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none cv:aria-pressed:border-primary cv:aria-pressed:bg-primary/20'
</script>

<template>
  <div class="cv:max-h-[214px] cv:overflow-auto cv:pr-1 cv:[scrollbar-width:thin]" data-part="ease-presets">
    <div class="cv:mb-1.5 cv:flex cv:max-w-[200px] cv:flex-wrap cv:gap-1">
      <button
        v-for="n in [...basic, ...extra]"
        :key="n"
        type="button"
        :class="[btn, 'cv:h-10 cv:w-[52px] cv:flex-col cv:gap-px']"
        :title="n"
        :aria-pressed="value === n"
        :data-ease="n"
        @click="emit('pick', n)"
      >
        <EaseIcon :value="n" class="cv:h-6 cv:w-full" />
        <span class="cv:max-w-full cv:truncate cv:text-[9px] cv:text-muted-foreground">{{ n }}</span>
      </button>
    </div>
    <div class="cv:grid cv:grid-cols-[56px_repeat(3,44px)] cv:items-center cv:gap-x-1 cv:gap-y-[3px] cv:text-xs">
      <span />
      <span v-for="d in ['In', 'Out', 'In-Out']" :key="d" class="cv:text-center cv:text-[10px] cv:text-muted-foreground">{{ d }}</span>
      <template v-for="r in rows" :key="r.label">
        <span class="cv:pr-1 cv:text-muted-foreground">{{ r.label }}</span>
        <template v-for="(n, i) in r.names" :key="i">
          <button v-if="n" type="button" :class="[btn, 'cv:h-[30px] cv:w-11']" :title="n" :aria-pressed="value === n" :data-ease="n" @click="emit('pick', n)">
            <EaseIcon :value="n" class="cv:size-full" />
          </button>
          <span v-else />
        </template>
      </template>
    </div>
  </div>
</template>
