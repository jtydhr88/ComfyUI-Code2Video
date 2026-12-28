<script setup lang="ts">
import type { Field, Row } from '../../core/fields'
import Icon from '../common/Icon.vue'
import Tip from '../common/Tip.vue'
import { iconBtn } from '../common/ui'
import FieldControl from './FieldControl.vue'
import { useLabels } from './labels'

const { field, value, set = false, row, disabled = false, part = 'field' } = defineProps<{ field: Field; value: unknown; set?: boolean; row?: Row; disabled?: boolean; part?: string }>()
const emit = defineEmits<{ change: [value: unknown, transient: boolean]; clear: [] }>()
const { labelOf, hintOf } = useLabels()
</script>

<template>
  <div :class="['cv:flex cv:min-h-6 cv:gap-2', field.type === 'map' || field.type === 'form' ? 'cv:items-start' : 'cv:items-center']" :data-part="part" :data-name="field.name">
    <Tip :text="hintOf(field)">
      <span class="cv:w-2/5 cv:shrink-0 cv:truncate cv:leading-6 cv:text-node-foreground cv:select-none">{{ labelOf(field) }}</span>
    </Tip>
    <FieldControl :field :value :row :disabled :name="labelOf(field)" @change="(v, tr) => emit('change', v, tr)" />
    <button
      v-if="set"
      type="button"
      :class="[iconBtn, 'cv:-mr-1 cv:h-6 cv:w-5 cv:min-w-5']"
      :disabled
      :title="$t(field.optional ? 'field.remove' : 'field.reset', { name: labelOf(field) })"
      :aria-label="$t(field.optional ? 'field.remove' : 'field.reset', { name: labelOf(field) })"
      data-part="field-clear"
      @click="emit('clear')"
    >
      <Icon :name="field.optional ? 'close' : 'undo'" />
    </button>
    <span v-else-if="part === 'field'" class="cv:-mr-1 cv:w-5 cv:shrink-0" />
  </div>
</template>
