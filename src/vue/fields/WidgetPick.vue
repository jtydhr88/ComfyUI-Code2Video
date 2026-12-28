<script setup lang="ts">
import { computed } from 'vue'

import { drivenNames } from '../../core/choices'
import PickInput from '../common/PickInput.vue'
import { field, label } from '../common/ui'
import { useWidgetHost } from '../widgetHost'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const { source, many = false, each } = host.spec as { source: string; many?: boolean; each?: string }
const count = each ? host.connected(each) : undefined
const text = computed(() => String(modelValue.value ?? ''))
const names = computed(() => (count ? drivenNames(text.value, Math.max(count.value, 1)) : [text.value]))

function set (i: number, v: string) {
  const next = [...names.value]
  next[i] = v
  modelValue.value = count ? next.join(', ') : v
  host.commit()
}
</script>

<template>
  <div class="cv:flex cv:w-full cv:flex-col cv:gap-1" data-part="widget-c2v-pick" @pointerdown.stop>
    <div v-for="(name, i) in names" :key="i" :class="[field, 'cv:gap-2 cv:pr-1']">
      <span :class="[label, 'cv:shrink-0']">{{ count ? $t('pick.driven', { n: i + 1 }) : host.label.value }}</span>
      <PickInput
        class="cv:flex-1"
        :value="name"
        :load="() => host.choices(source)"
        :many
        :name="count ? `${host.inputName} ${i + 1}` : host.inputName"
        :placeholder="$t('pick.none')"
        :disabled="host.linked.value"
        @change="set(i, $event)"
      />
    </div>
  </div>
</template>
