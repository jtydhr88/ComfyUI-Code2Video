<script setup lang="ts">
import { ref } from 'vue'

import { type Field, firstValue, type Row, withField } from '../../core/fields'
import Icon from '../common/Icon.vue'
import PickInput from '../common/PickInput.vue'
import { iconBtn } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import FieldControl from './FieldControl.vue'

const { field, value, row = {}, disabled = false, name } = defineProps<{ field: Field; value: Row; row?: Row; disabled?: boolean; name: string }>()
const emit = defineEmits<{ change: [value: Row, transient: boolean] }>()
const host = useWidgetHost()
const fresh = ref('')

function rename (from: string, to: string) {
  if (to && !(to in value)) emit('change', Object.fromEntries(Object.entries(value).map(([k, v]) => [k === from ? to : k, v])), false)
}

function add (key: string) {
  if (key && !(key in value)) emit('change', withField(value, key, firstValue(field.of!)), false)
  fresh.value = ''
}
</script>

<template>
  <div class="cv:flex cv:min-w-0 cv:flex-1 cv:flex-col cv:gap-1" data-part="map-field">
    <div v-for="(v, k) in value" :key="k" class="cv:flex cv:min-w-0 cv:items-center cv:gap-1" data-part="map-entry">
      <PickInput class="cv:w-2/5 cv:shrink-0" :value="String(k)" :load="() => host.choices(field.source!, row)" :name :disabled @change="rename(String(k), $event)" />
      <FieldControl :field="field.of!" :value="v" :name="`${name} ${k}`" :disabled @change="(x, tr) => emit('change', withField(value, String(k), x), tr)" />
      <button type="button" :class="[iconBtn, 'cv:w-5 cv:min-w-5']" :disabled :title="$t('field.remove', { name: k })" :aria-label="$t('field.remove', { name: k })" @click="emit('change', withField(value, String(k), undefined), false)">
        <Icon name="close" />
      </button>
    </div>
    <PickInput class="cv:w-full" :value="fresh" :load="() => host.choices(field.source!, row)" :placeholder="$t('field.addEntry')" :name="$t('field.addEntry')" :disabled @change="add" />
  </div>
</template>
