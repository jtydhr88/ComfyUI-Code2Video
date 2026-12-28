<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue'

import { addColumn, addRow, hasCorner, isText, labelOf, misread, moveColumn, moveRow, nameOf, pastedRows, pasteInto, readTable, removeColumn, removeRow, setCell, shown, type Table, writeTable } from '../../core/chartTable'
import { cn } from '../cn'
import Icon from '../common/Icon.vue'
import { btn, iconBtn, input } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import FormTabs from './FormTabs.vue'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const text = computed(() => String(modelValue.value ?? ''))
const formField = computed(() => text.value.trim().match(/^\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}$/)?.[1])
const table = shallowRef<Table | null>(null)
const error = ref('')
const draft = ref<{ r: number; c: number; text: string } | null>(null)
const grid = useTemplateRef<HTMLElement>('grid')
let last: string | undefined

watch(text, (v) => {
  if (v === last) return
  last = v
  error.value = ''
  table.value = null
  if (formField.value) return
  try {
    table.value = readTable(v)
  } catch (e) {
    error.value = (e as Error).message
  }
}, { immediate: true })

const columns = computed(() => table.value?.names.length ?? 0)
const several = computed(() => columns.value > 1 && !table.value!.long)

function write (t: Table, transient = false) {
  table.value = t
  last = writeTable(t)
  if (last !== text.value) modelValue.value = last
  if (transient) host.preview()
  else host.commit()
}

function valueAt (t: Table, r: number, c: number): string {
  if (draft.value?.r === r && draft.value.c === c) return draft.value.text
  if (r < 0) return c < 0 ? t.corner : t.names[c] ?? ''
  return shown(c < 0 ? t.labels?.[r] : t.cells[r][c])
}

const hintAt = (t: Table, r: number, c: number) => (r < 0 ? c < 0 ? '' : nameOf(t, c) : c < 0 ? labelOf(t, r) : '')
const bad = (t: Table, r: number, c: number) => r >= 0 && c >= 0 && misread(t, r, c)

function typing (r: number, c: number, e: Event) {
  const { value } = e.target as HTMLInputElement
  draft.value = { r, c, text: value }
  write(setCell(table.value!, r, c, value), true)
}

function done () {
  if (!draft.value) return
  draft.value = null
  host.commit()
}

function focus (r: number, c: number) {
  void nextTick(() => {
    const cell = grid.value?.querySelector<HTMLInputElement>(`[data-cell="${r},${c}"]`)
    cell?.focus()
    cell?.select()
  })
}

function step (r: number, c: number, grow: boolean) {
  const rows = table.value!.cells.length
  if (r < -1 || r === rows && (!grow || host.linked.value)) return
  done()
  if (r === rows) write(addRow(table.value!))
  focus(r, c)
}

function paste (r: number, c: number, e: ClipboardEvent) {
  const rows = pastedRows(e.clipboardData?.getData('text/plain') ?? '')
  if (!rows || host.linked.value) return
  e.preventDefault()
  draft.value = null
  write(pasteInto(table.value!, r, c, rows))
}

function append () {
  write(addRow(table.value!))
  focus(table.value!.cells.length - 1, table.value!.labels ? -1 : 0)
}

function widen () {
  write(addColumn(table.value!))
  focus(-1, table.value!.names.length - 1)
}

const small = cn(iconBtn, 'cv:w-5 cv:min-w-5')
const cell = cn(input, 'cv:w-full cv:min-w-0 cv:text-ellipsis cv:placeholder:text-muted-foreground')
</script>

<template>
  <FormTabs part="widget-c2v-table" :text @type="modelValue = $event; host.preview()" @done="host.commit()">
    <template #form>{{ $t('keys.table') }}</template>
    <template v-if="formField || !/^\s*[[{]/.test(text)" #raw>{{ $t('rows.text') }}</template>
    <p v-if="formField" class="cv:m-0 cv:text-muted-foreground">{{ $t('table.form', { name: formField }) }}</p>
    <p v-else-if="error" role="alert" class="cv:m-0 cv:text-destructive">{{ $t('rows.invalid', { message: error }) }}</p>
    <template v-else-if="table">
      <div class="cv:max-h-80 cv:overflow-auto cv:[scrollbar-width:thin]" data-capture-wheel="true">
        <div ref="grid" class="cv:grid cv:items-center cv:gap-1" :style="{ gridTemplateColumns: `minmax(72px, 1.2fr) repeat(${columns}, minmax(64px, 1fr)) 60px` }" data-part="table">
          <template v-if="several">
            <span />
            <span v-for="(_, c) in table.names" :key="c" class="cv:flex cv:justify-center" data-part="column-tools">
              <button type="button" :class="small" :disabled="!c || host.linked.value" :title="$t('table.left')" :aria-label="$t('table.left')" @click="write(moveColumn(table, c, c - 1))"><Icon name="chevron" class="cv:rotate-180" /></button>
              <button type="button" :class="small" :disabled="c === columns - 1 || host.linked.value" :title="$t('table.right')" :aria-label="$t('table.right')" @click="write(moveColumn(table, c, c + 1))"><Icon name="chevron" /></button>
              <button type="button" :class="small" :disabled="host.linked.value" :title="$t('table.removeColumn')" :aria-label="$t('table.removeColumn')" @click="write(removeColumn(table, c))"><Icon name="trash" /></button>
            </span>
            <span />
          </template>
          <template v-for="(_, i) in table.cells.length + 1" :key="i">
            <input
              v-for="(_, j) in columns + 1"
              :key="j"
              :value="valueAt(table, i - 1, j - 1)"
              :placeholder="hintAt(table, i - 1, j - 1)"
              :readonly="host.linked.value || !i && !j && !hasCorner(table)"
              :aria-label="i ? `${labelOf(table, i - 1)} ${j ? nameOf(table, j - 1) : table.corner}` : $t('table.header', { n: j + 1 })"
              :aria-invalid="bad(table, i - 1, j - 1)"
              :title="bad(table, i - 1, j - 1) ? $t('table.notNumber', { value: valueAt(table, i - 1, j - 1) }) : valueAt(table, i - 1, j - 1)"
              :data-cell="`${i - 1},${j - 1}`"
              spellcheck="false"
              autocomplete="off"
              :class="cn(cell, !i && 'cv:bg-accent/40 cv:font-semibold', j && !isText(table, j - 1) && 'cv:text-right cv:tabular-nums', bad(table, i - 1, j - 1) && 'cv:border-destructive')"
              @input="typing(i - 1, j - 1, $event)"
              @blur="done"
              @paste="paste(i - 1, j - 1, $event)"
              @keydown.enter.prevent="step(i - 1 + ($event.shiftKey ? -1 : 1), j - 1, true)"
              @keydown.down.prevent="step(i, j - 1, false)"
              @keydown.up.prevent="step(i - 2, j - 1, false)"
            >
            <span v-if="!i" />
            <span v-else class="cv:flex" data-part="row-tools">
              <button type="button" :class="small" :disabled="i === 1 || host.linked.value" :title="$t('rows.up')" :aria-label="$t('rows.up')" @click="write(moveRow(table, i - 1, i - 2))"><Icon name="chevron" class="cv:-rotate-90" /></button>
              <button type="button" :class="small" :disabled="i === table.cells.length || host.linked.value" :title="$t('rows.down')" :aria-label="$t('rows.down')" @click="write(moveRow(table, i - 1, i))"><Icon name="chevron" class="cv:rotate-90" /></button>
              <button type="button" :class="small" :disabled="host.linked.value" :title="$t('rows.remove')" :aria-label="$t('rows.remove')" @click="write(removeRow(table, i - 1))"><Icon name="trash" /></button>
            </span>
          </template>
        </div>
      </div>
      <div class="cv:flex cv:gap-1">
        <button type="button" :class="[btn, 'cv:flex-1 cv:bg-accent/40']" :disabled="host.linked.value" data-part="table-row" @click="append">+ {{ $t('table.addRow') }}</button>
        <button v-if="!table.long" type="button" :class="[btn, 'cv:flex-1 cv:bg-accent/40']" :disabled="host.linked.value" data-part="table-column" @click="widen">+ {{ $t('table.addColumn') }}</button>
      </div>
      <p class="cv:m-0 cv:text-2xs cv:text-muted-foreground">{{ $t('table.paste') }}</p>
    </template>
  </FormTabs>
</template>
