<script setup lang="ts">
import { ref } from 'vue'

import Icon from '../common/Icon.vue'
import { iconBtn } from '../common/ui'
import { useWidgetHost } from '../widgetHost'

const { value } = defineProps<{ value: [number, number] }>()
const emit = defineEmits<{ pick: [value: [number, number]] }>()
const host = useWidgetHost()
const picking = ref(false)

async function start () {
  picking.value = true
  const at = await host.pickPoint(value).finally(() => { picking.value = false })
  if (at) emit('pick', at)
}
</script>

<template>
  <button
    v-if="host.canPick"
    type="button"
    :class="[iconBtn, 'cv:w-6']"
    :disabled="host.linked.value"
    :aria-pressed="picking"
    :title="$t('vector.pick')"
    :aria-label="$t('vector.pick')"
    data-part="pick-point"
    @click="start"
  >
    <Icon name="target" />
  </button>
</template>
