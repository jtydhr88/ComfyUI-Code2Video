<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import Icon from '../common/Icon.vue'
import type { StageMessage } from './usePlayer'

const { message } = defineProps<{ message: StageMessage }>()
defineEmits<{ chrome: []; go: [node: string] }>()
const { t, te } = useI18n()

const quiet = computed(() => message.code === 'nothing_yet' || message.code === 'needs_run')
const covered = computed(() => message.code !== 'not_covered')
const title = computed(() => {
  if (!covered.value) return t('composition.notCovered')
  return te(`composition.errors.${message.code}`) ? t(`composition.errors.${message.code}`) : t('composition.errors.default')
})
const text = computed(() => {
  if (message.code === 'invalid' && !message.message) return t('composition.invalidEmpty')
  if (message.code === 'unknown_composition') return t('composition.expired')
  return message.message
})
const list = computed(() => message.uncovered ?? [])
</script>

<template>
  <div class="cv:absolute cv:inset-0 cv:flex cv:items-center cv:justify-center cv:p-3.5 cv:text-center">
    <p v-if="quiet" role="status" class="cv:m-0 cv:max-w-[80%] cv:text-xs cv:whitespace-pre-line cv:text-muted-foreground">{{ text }}</p>
    <div v-else role="alert" class="cv:flex cv:max-h-full cv:max-w-[92%] cv:flex-col cv:items-center cv:gap-1.5 cv:overflow-auto cv:rounded-lg cv:border cv:border-node-border cv:bg-popover/90 cv:px-3 cv:py-2.5 cv:text-xs cv:text-foreground">
      <div v-if="!message.told" class="cv:flex cv:items-center cv:gap-1.5 cv:font-semibold">
        <span :class="covered ? 'cv:text-destructive' : 'cv:text-primary'"><Icon name="warn" /></span>
        {{ title }}
      </div>
      <ul v-if="!covered && list.length" class="cv:m-0 cv:list-disc cv:pl-4 cv:text-left cv:text-muted-foreground">
        <li v-for="(l, i) in list.slice(0, 6)" :key="i">
          {{ [l.label, l.what, l.reason].filter(Boolean).join(': ') }}
        </li>
        <li v-if="list.length > 6">
          {{ $t('composition.more', { n: list.length - 6 }) }}
        </li>
      </ul>
      <div v-else class="cv:whitespace-pre-line cv:text-muted-foreground">
        <span v-if="message.told" class="cv:text-destructive"><Icon name="warn" class="cv:mr-1 cv:inline cv:align-text-bottom" /></span>{{ text }}
      </div>
      <button
        v-if="message.node"
        type="button"
        class="cv:h-6 cv:cursor-pointer cv:rounded-md cv:border cv:border-node-border cv:bg-input cv:px-2.5 cv:text-foreground cv:hover:bg-accent"
        data-part="go-to-node"
        @click="$emit('go', message.node)"
      >
        {{ $t('composition.goToNode') }}
      </button>
      <button
        v-if="!covered"
        type="button"
        class="cv:h-6 cv:cursor-pointer cv:rounded-md cv:border cv:border-node-border cv:bg-input cv:px-2.5 cv:text-foreground cv:hover:bg-accent"
        :title="$t('composition.chromeTitle')"
        @click="$emit('chrome')"
      >
        {{ $t('composition.chrome') }}
      </button>
    </div>
  </div>
</template>
