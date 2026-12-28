<script setup lang="ts">
import { computed } from 'vue'

import { type Field, firstValue, inferred, type Row, withField } from '../../core/fields'
import OptionPopover from '../common/OptionPopover.vue'
import FieldRow from './FieldRow.vue'
import { useLabels } from './labels'

const { fields, value, disabled = false } = defineProps<{ fields: Field[]; value: Row; disabled?: boolean }>()
const emit = defineEmits<{ change: [value: Row, transient: boolean] }>()
const { labelOf } = useLabels()

const known = computed(() => new Set(fields.map((f) => f.name)))
const shown = computed(() => [...fields.filter((f) => !f.optional || f.name in value), ...inferred(value).filter((f) => !known.value.has(f.name))])
const more = computed(() => fields.filter((f) => f.optional && !(f.name in value)))

function add (name: string) {
  emit('change', withField(value, name, firstValue(fields.find((f) => f.name === name)!)), false)
}
</script>

<template>
  <FieldRow
    v-for="f in shown"
    :key="f.name"
    :field="f"
    :value="value[f.name] ?? f.default ?? undefined"
    :set="f.name in value"
    :row="value"
    :disabled
    @change="(v, tr) => emit('change', withField(value, f.name, v), tr)"
    @clear="emit('change', withField(value, f.name, undefined), false)"
  />
  <div v-if="more.length" class="cv:flex cv:h-6 cv:items-center cv:text-muted-foreground" data-part="more-fields">
    <OptionPopover
      :options="more.map((f) => f.name)"
      :labels="Object.fromEntries(more.map((f) => [f.name, labelOf(f)]))"
      :chosen="() => false"
      :disabled
      :title="$t('field.add')"
      :empty="$t('pick.empty')"
      @pick="add"
    >
      <span class="cv:flex-1 cv:text-right">{{ $t('field.add') }}</span>
    </OptionPopover>
  </div>
</template>
