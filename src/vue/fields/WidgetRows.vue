<script setup lang="ts">
import { computed, ref } from 'vue'

import { type Field, type Row, withField } from '../../core/fields'
import { newRow } from '../../core/newRow'
import { type Codec, moved, readRows, writeRows } from '../../core/rows'
import Icon from '../common/Icon.vue'
import { btn, iconBtn } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import FieldControl from './FieldControl.vue'
import FormTabs from './FormTabs.vue'
import { useLabels } from './labels'
import PickPoint from './PickPoint.vue'
import RecordFields from './RecordFields.vue'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const { labelOf } = useLabels()
const codec = host.spec.codec as Codec
const fields = (host.spec.fields as Field[]).map((f) => ({ ...f, owner: `nodes.${host.comfyClass}` }))
const point = host.spec.pick as [string, string] | undefined
const inline = fields.length <= 4 && fields.every((f) => !['map', 'form', 'text', 'vec3', 'xyz'].includes(f.type))
const open = ref(0)

const text = computed(() => String(modelValue.value ?? ''))
const doc = computed(() => {
  try {
    return { rows: readRows(text.value, codec), error: '' }
  } catch (e) {
    return { rows: [] as Row[], error: (e as Error).message }
  }
})
const columns = computed(() => {
  const used = (f: Field) => doc.value.rows.some((r) => f.name in r)
  return fields.filter((f) => used(f) || !f.optional && (f.name !== 'value' || !doc.value.rows.length || fields.length === 1))
})
const keyword = computed(() => ('keyword' in codec && codec.keyword && text.value.trim() === codec.keyword ? codec.keyword : ''))

function write (rows: Row[], transient: boolean) {
  modelValue.value = writeRows(rows, codec, text.value)
  if (transient) host.preview()
  else host.commit()
}

const change = (i: number, row: Row, transient: boolean) => write(doc.value.rows.map((r, j) => (j === i ? row : r)), transient)

function move (i: number, to: number) {
  write(moved(doc.value.rows, i, to), false)
  open.value = to
}

function add () {
  open.value = doc.value.rows.length
  write([...doc.value.rows, newRow(doc.value.rows, fields, codec.kind === 'named' || codec.kind === 'dict')], false)
}

function titleOf (r: Row, i: number): string {
  const time = r.at ?? r.t
  const name = r.name ?? r.property ?? r.type ?? r.preset ?? (time === undefined ? '' : `${String(time)} s`)
  return name ? `${i + 1} · ${String(name)}` : String(i + 1)
}
</script>

<template>
  <FormTabs part="widget-c2v-rows" :text @type="modelValue = $event; host.preview()" @done="host.commit()">
    <template v-if="codec.kind === 'lines' || !text.trim().startsWith('[') && !text.trim().startsWith('{') && (codec.kind === 'numbers' || codec.kind === 'words')" #raw>{{ $t('rows.text') }}</template>
    <p v-if="doc.error" role="alert" class="cv:m-0 cv:text-destructive">{{ $t('rows.invalid', { message: doc.error }) }}</p>
    <template v-else>
      <p v-if="!doc.rows.length" class="cv:m-0 cv:text-muted-foreground">{{ keyword ? $t('rows.keyword', { value: keyword }) : $t('rows.none') }}</p>
      <div v-if="inline && doc.rows.length && columns.length > 1" class="cv:flex cv:gap-1 cv:pr-[78px] cv:text-2xs cv:text-muted-foreground">
        <span v-for="f in columns" :key="f.name" class="cv:min-w-0 cv:flex-1 cv:truncate">{{ labelOf(f) }}</span>
      </div>
      <div
        v-for="(r, i) in doc.rows"
        :key="i"
        :class="inline ? 'cv:flex cv:items-center cv:gap-1' : 'cv:flex cv:flex-col cv:gap-1.5 cv:rounded-md cv:border cv:border-node-border cv:p-1.5'"
        data-part="row"
      >
        <template v-if="inline">
          <template v-if="r.anchor !== undefined">
            <FieldControl :field="columns[0]" :value="r[columns[0].name]" :name="`${labelOf(columns[0])} ${i + 1}`" :disabled="host.linked.value" @change="(v, tr) => change(i, withField(r, columns[0].name, v), tr)" />
            <FieldControl :field="{ name: 'anchor', type: 'int', min: 0 }" :value="r.anchor" :name="`${$t('rows.anchor')} ${i + 1}`" :disabled="host.linked.value" @change="(v, tr) => change(i, withField(r, 'anchor', v), tr)" />
          </template>
          <FieldControl
            v-for="f in r.anchor !== undefined ? [] : columns"
            :key="f.name"
            class="cv:min-w-0 cv:flex-1"
            :field="f"
            :value="r[f.name]"
            :row="r"
            :name="`${labelOf(f)} ${i + 1}`"
            :disabled="host.linked.value"
            @change="(v, tr) => change(i, withField(r, f.name, v), tr)"
          />
        </template>
        <button v-else type="button" class="cv:flex cv:min-w-0 cv:flex-1 cv:cursor-pointer cv:items-center cv:gap-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-xs cv:text-foreground" :aria-expanded="open === i" data-part="row-title" @click="open = open === i ? -1 : i">
          <Icon name="chevron" :class="open === i && 'cv:rotate-90'" />
          <span class="cv:truncate">{{ titleOf(r, i) }}</span>
        </button>
        <span :class="['cv:flex cv:shrink-0', !inline && 'cv:-mt-6.5 cv:ml-auto']">
          <PickPoint v-if="point && r.anchor === undefined" :value="[Number(r[point[0]] ?? 0.5), Number(r[point[1]] ?? 0.5)]" @pick="([x, y]) => change(i, { ...r, [point![0]]: x, [point![1]]: y }, false)" />
          <button type="button" :class="[iconBtn, 'cv:w-5 cv:min-w-5']" :disabled="!i || host.linked.value" :title="$t('rows.up')" :aria-label="$t('rows.up')" @click="move(i, i - 1)"><Icon name="chevron" class="cv:-rotate-90" /></button>
          <button type="button" :class="[iconBtn, 'cv:w-5 cv:min-w-5']" :disabled="i === doc.rows.length - 1 || host.linked.value" :title="$t('rows.down')" :aria-label="$t('rows.down')" @click="move(i, i + 1)"><Icon name="chevron" class="cv:rotate-90" /></button>
          <button type="button" :class="[iconBtn, 'cv:w-5 cv:min-w-5']" :disabled="host.linked.value" :title="$t('rows.remove')" :aria-label="$t('rows.remove')" data-part="row-remove" @click="write(doc.rows.filter((_, j) => j !== i), false)"><Icon name="trash" /></button>
        </span>
        <RecordFields v-if="!inline && open === i" :fields :value="r" :disabled="host.linked.value" @change="(v, tr) => change(i, v, tr)" />
      </div>
      <button type="button" :class="[btn, 'cv:w-full cv:bg-accent/40']" :disabled="host.linked.value" data-part="row-add" @click="add">+ {{ $t('rows.add') }}</button>
    </template>
  </FormTabs>
</template>
