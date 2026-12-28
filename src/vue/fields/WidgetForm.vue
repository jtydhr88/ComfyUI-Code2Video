<script setup lang="ts">
import { computed, ref } from 'vue'

import { type FieldType, firstValue, readRecord, type Row, withField } from '../../core/fields'
import { btn, input } from '../common/ui'
import PickInput from '../common/PickInput.vue'
import { useWidgetHost } from '../widgetHost'
import FormTabs from './FormTabs.vue'
import RecordFields from './RecordFields.vue'

const KINDS: FieldType[] = ['number', 'color', 'string', 'bool', 'vec2']

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const source = String(host.spec.source)
const free = source === 'free'
const text = computed(() => String(modelValue.value ?? ''))
const doc = computed(() => readRecord(text.value))
const fields = computed(() => (free ? [] : host.fields(source)))
const fresh = ref('')
const kind = ref<string>('number')

function write (v: Row, transient: boolean) {
  modelValue.value = JSON.stringify(v)
  if (transient) host.preview()
  else host.commit()
}

function add () {
  const name = fresh.value.trim()
  if (!name || name in doc.value.value) return
  write(withField(doc.value.value, name, firstValue({ name, type: kind.value as FieldType })), false)
  fresh.value = ''
}
</script>

<template>
  <FormTabs part="widget-c2v-form" :text @type="modelValue = $event; host.preview()" @done="host.commit()">
    <p v-if="doc.error" role="alert" class="cv:m-0 cv:text-destructive">{{ $t('params.invalid', { message: doc.error }) }}</p>
    <template v-else>
      <p v-if="!free && !fields.length && !Object.keys(doc.value).length" class="cv:m-0 cv:text-muted-foreground">{{ $t(`form.${source}`) }}</p>
      <RecordFields :fields :value="doc.value" :disabled="host.linked.value" @change="write" />
      <form v-if="free" class="cv:flex cv:items-center cv:gap-1" data-part="new-field" @submit.prevent="add">
        <input v-model="fresh" :disabled="host.linked.value" :placeholder="$t('field.newName')" :aria-label="$t('field.newName')" spellcheck="false" :class="[input, 'cv:min-w-0 cv:flex-1']">
        <PickInput class="cv:w-24" :value="kind" :fixed="KINDS" :name="$t('field.newType')" @change="kind = $event" />
        <button type="submit" :class="btn" :disabled="!fresh.trim()">{{ $t('field.addNew') }}</button>
      </form>
    </template>
  </FormTabs>
</template>
