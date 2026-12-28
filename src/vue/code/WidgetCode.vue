<script setup lang="ts">
import { computed, nextTick, useTemplateRef } from 'vue'

import { type GlslKind, indentSelection, tokenizeGlsl } from '../../core/glsl'
import { useWidgetHost } from '../widgetHost'

const modelValue = defineModel<string>({ default: '' })

const host = useWidgetHost()
const area = useTemplateRef<HTMLTextAreaElement>('area')
const pre = useTemplateRef<HTMLPreElement>('pre')
const gutter = useTemplateRef<HTMLDivElement>('gutter')
let dirty = false

const text = computed(() => String(modelValue.value ?? ''))
const tokens = computed(() => tokenizeGlsl(text.value))
const lineCount = computed(() => text.value.split('\n').length)
const lines = computed(() => Array.from({ length: lineCount.value }, (_, i) => i + 1).join('\n'))

const KIND_CLASS: Record<GlslKind, string> = {
  '': '',
  keyword: 'cv:text-chart-4',
  type: 'cv:text-chart-5',
  builtin: 'cv:text-chart-1',
  number: 'cv:text-chart-2',
  comment: 'cv:text-muted-foreground cv:italic',
  preprocessor: 'cv:text-destructive',
  uniform: 'cv:text-chart-3',
}

function edit (v: string) {
  modelValue.value = v
  dirty = true
  host.preview()
}

function flush () {
  if (!dirty) return
  dirty = false
  host.commit()
}

function sync () {
  const a = area.value
  if (!a) return
  if (pre.value) { pre.value.scrollTop = a.scrollTop; pre.value.scrollLeft = a.scrollLeft }
  if (gutter.value) gutter.value.scrollTop = a.scrollTop
}

function onKey (e: KeyboardEvent) {
  const a = e.target as HTMLTextAreaElement
  if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) {
    e.preventDefault()
    const r = indentSelection(a.value, a.selectionStart, a.selectionEnd)
    edit(r.text)
    void nextTick(() => { a.setSelectionRange(r.caret, r.caret); sync() })
  } else if ((e.key === 's' || e.key === 'Enter') && (e.ctrlKey || e.metaKey)) {
    e.preventDefault()
    flush()
  }
}
</script>

<template>
  <div
    class="cv:flex cv:w-full cv:shrink-0 cv:flex-col cv:overflow-hidden cv:rounded-md cv:border-[length:var(--node-widget-border-width,0)] cv:border-node-border cv:bg-input cv:focus-within:ring-1 cv:focus-within:ring-ring"
    data-part="widget-c2v-code"
  >
    <div class="cv:flex cv:h-6 cv:shrink-0 cv:items-center cv:gap-2 cv:px-3 cv:text-2xs cv:text-node-foreground">
      <span class="cv:min-w-0 cv:truncate">{{ host.label.value }}</span>
      <span class="cv:ml-auto cv:text-muted-foreground cv:tabular-nums">{{ $t('codeField.lines', { n: lineCount }, lineCount) }}</span>
    </div>
    <div class="cv:flex cv:h-[250px] cv:min-h-0 cv:border-t cv:border-node-border cv:font-mono cv:text-xs cv:leading-[18px]">
      <div
        ref="gutter"
        aria-hidden="true"
        class="cv:shrink-0 cv:overflow-hidden cv:border-r cv:border-node-border cv:py-1.5 cv:pr-1.5 cv:pl-2 cv:text-right cv:whitespace-pre cv:text-muted-foreground/70 cv:select-none"
      >{{ lines }}{{ '\n' }}</div>
      <div class="cv:relative cv:min-w-0 cv:flex-1">
        <pre
          ref="pre"
          aria-hidden="true"
          class="cv:pointer-events-none cv:absolute cv:inset-0 cv:m-0 cv:overflow-hidden cv:px-2 cv:py-1.5 cv:font-mono cv:whitespace-pre cv:text-foreground cv:[tab-size:2]"
          data-part="code-highlight"
        ><span v-for="(tok, i) in tokens" :key="i" :class="KIND_CLASS[tok.kind]">{{ tok.text }}</span>{{ '\n' }}</pre>
        <textarea
          ref="area"
          :value="text"
          :readonly="host.linked.value"
          :placeholder="$t('codeField.placeholder')"
          :aria-label="$t('codeField.label', { name: host.inputName })"
          wrap="off"
          spellcheck="false"
          autocomplete="off"
          data-capture-wheel="true"
          class="cv:absolute cv:inset-0 cv:m-0 cv:size-full cv:resize-none cv:overflow-auto cv:[scrollbar-width:thin] cv:border-0 cv:bg-transparent cv:px-2 cv:py-1.5 cv:font-mono cv:whitespace-pre cv:text-transparent cv:caret-foreground cv:outline-none cv:[tab-size:2] cv:selection:bg-primary/35 cv:placeholder:text-muted-foreground"
          @input="edit(($event.target as HTMLTextAreaElement).value)"
          @blur="flush"
          @scroll="sync"
          @keydown.stop="onKey"
          @keyup.stop
          @pointerdown.capture.stop
          @pointermove.capture.stop
          @pointerup.capture.stop
        />
      </div>
    </div>
  </div>
</template>
