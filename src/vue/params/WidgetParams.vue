<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { parseParams, withDefault } from '../../core/paramsDoc'
import FieldRow from '../fields/FieldRow.vue'
import FormTabs from '../fields/FormTabs.vue'
import { useWidgetHost } from '../widgetHost'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const { locale } = useI18n()
const text = computed(() => String(modelValue.value ?? ''))
const doc = computed(() => parseParams(text.value, locale.value))

function change (name: string, value: unknown, transient: boolean) {
  modelValue.value = withDefault(text.value, name, value)
  if (transient) host.preview()
  else host.commit()
}
</script>

<template>
  <FormTabs part="widget-c2v-params" class="cv:min-h-37.5" :text @type="modelValue = $event; host.preview()" @done="host.commit()">
    <p v-if="doc.error" role="alert" class="cv:m-0 cv:text-destructive">{{ $t('params.invalid', { message: doc.error }) }}</p>
    <p v-else-if="!doc.params.length" class="cv:m-0 cv:text-muted-foreground">{{ $t('params.empty') }}</p>
    <FieldRow v-for="f in doc.params" :key="f.name" part="param" :field="f" :value="f.default" :disabled="host.linked.value" @change="(v, tr) => change(f.name, v, tr)" />
  </FormTabs>
</template>
