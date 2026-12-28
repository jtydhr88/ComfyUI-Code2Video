<script setup lang="ts">
import { useResizeObserver } from '@vueuse/core'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { easingLabel } from '../../core/easing'
import { channelCount, frameKeys, graphValueAt, type GraphView, mapper, segEasing } from '../../core/keyGraph'
import { btn } from '../common/ui'
import { drawGraph, type GraphPalette } from './graphDraw'
import GraphMenu from './GraphMenu.vue'
import type { KeyDocState } from './useKeyDoc'
import { useGraphPointer } from './useGraphPointer'

const { kd, beats = false, disabled = false } = defineProps<{ kd: KeyDocState; beats?: boolean; disabled?: boolean }>()
const { t: tr } = useI18n()

const RULER = 20
const wrap = useTemplateRef<HTMLDivElement>('wrap')
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const probes = useTemplateRef<HTMLDivElement>('probes')
const size = ref({ w: 0, h: 0 })
const view = ref<GraphView>({ x0: 0, x1: 2, y0: -0.1, y1: 1.1 })
const active = ref(0)
const visible = ref(new Set([0]))
const menu = ref<{ x: number; y: number } | null>(null)

const channels = computed(() => (kd.error.value ? 0 : channelCount(kd.keys.value)))
const box = () => ({ w: size.value.w, h: size.value.h, top: RULER })
let pending = false

function palette (): GraphPalette {
  const c = [...(probes.value?.children ?? [])].map((e) => getComputedStyle(e).color)
  return { fg: c[0], dim: c[1], border: c[2], bg: c[3], panel: c[4], accent: c[5], channels: c.slice(6, 10) }
}

function draw () {
  const cv = canvas.value
  const ctx = cv?.getContext('2d')
  if (!cv || !ctx || !channels.value || size.value.w < 4) return
  const dpr = window.devicePixelRatio || 1
  cv.width = Math.round(size.value.w * dpr)
  cv.height = Math.round(size.value.h * dpr)
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  drawGraph(ctx, {
    keys: kd.keys.value, channels: channels.value, active: active.value, visible: visible.value, selected: kd.selected.value,
    def: kd.defaultEasing.value, view: view.value, box: box(), fps: 30, beat: beats ? timeText : undefined, showHandles: ptr.showHandles, marquee: ptr.marquee.value,
  }, palette())
}

function redraw () {
  if (pending) return
  pending = true
  void nextTick(() => { pending = false; draw() })
}

const ptr = useGraphPointer(kd, { view, box, channels: () => channels.value, active: () => active.value, disabled: () => disabled, redraw })

function frameAll () {
  view.value = frameKeys(kd.keys.value, channels.value, visible.value, kd.defaultEasing.value)
  redraw()
}

let framed = false
useResizeObserver(wrap, (entries) => {
  const r = entries[0].contentRect
  size.value = { w: r.width, h: r.height }
  if (!framed && r.width > 0) { framed = true; frameAll() }
  redraw()
})

watch(channels, (n, o) => {
  if (active.value >= n) active.value = 0
  if (n !== o) frameAll()
})
watch(() => [kd.doc.value, kd.selected.value, kd.defaultEasing.value, view.value, active.value, visible.value, beats], redraw, { deep: false })

function chip (c: number, e: MouseEvent) {
  const v = new Set(visible.value)
  if (e.shiftKey && c !== active.value) { if (v.has(c)) v.delete(c); else v.add(c) } else { active.value = c; v.add(c) }
  visible.value = v
}

function key (e: KeyboardEvent) {
  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); if (!disabled) kd.remove([...kd.selected.value]) }
  else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); frameAll() }
  else if (e.key === 'a' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); kd.selected.value = new Set(kd.keys.value.map((_, i) => i)) }
}

function openMenu (e: MouseEvent) {
  const [mx, my] = ptr.local(e)
  const h = ptr.hit(mx, my)
  if (h && !kd.selected.value.has(h.i)) kd.select(h.i)
  menu.value = { x: e.clientX, y: e.clientY }
}

const timeText = (t: number | string) => (beats ? tr('keys.beat', { n: t }) : `${t}s`)

const readout = computed(() => {
  if (!channels.value) return ''
  const [mx] = ptr.mouse.value
  if (mx >= 0) {
    const t = mapper(view.value, box()).xt(mx)
    return `t ${timeText(t.toFixed(2))}  ${channels.value > 1 ? 'xyzw'[active.value] + ' ' : ''}${graphValueAt(kd.keys.value, t, active.value, channels.value, kd.defaultEasing.value).toFixed(3)}`
  }
  const sel = [...kd.selected.value]
  if (sel.length !== 1) return ''
  const k = kd.keys.value[sel[0]]
  return k ? `${sel[0] + 1}: ${timeText(k.t)} · ${easingLabel(segEasing(kd.keys.value, sel[0], kd.defaultEasing.value))}` : ''
})

const message = computed(() => (kd.error.value ? 'keys.error' : !channels.value ? 'keys.notNumeric' : null))

defineExpose({ frameAll: () => nextTick(frameAll) })
const CHANNEL = ['cv:text-destructive', 'cv:text-chart-3', 'cv:text-chart-1', 'cv:text-chart-2']
</script>

<template>
  <div class="cv:flex cv:min-h-0 cv:flex-1 cv:flex-col" data-part="key-graph">
    <div class="cv:flex cv:h-8 cv:shrink-0 cv:items-center cv:gap-1 cv:border-b cv:border-node-border cv:px-1">
      <button
        v-for="c in channels"
        :key="c"
        type="button"
        :class="['cv:inline-flex cv:h-[22px] cv:cursor-pointer cv:items-center cv:gap-1.5 cv:rounded-full cv:border cv:bg-input cv:px-2 cv:font-mono cv:text-xs', c - 1 === active ? 'cv:border-primary' : 'cv:border-node-border', visible.has(c - 1) ? 'cv:text-foreground' : 'cv:text-muted-foreground']"
        :title="$t('keys.channelTitle')"
        :aria-pressed="c - 1 === active"
        data-part="graph-channel"
        @click="chip(c - 1, $event)"
      >
        <i :class="['cv:size-2 cv:rounded-full cv:border-[1.5px] cv:border-current', CHANNEL[c - 1]]" :style="{ background: visible.has(c - 1) ? 'currentColor' : 'transparent' }" />
        <span>{{ channels === 1 ? $t('keys.value') : 'xyzw'[c - 1] }}</span>
      </button>
      <span class="cv:flex-1" />
      <button
        type="button"
        :class="btn"
        :title="$t('keys.frameTitle')"
        data-part="graph-frame"
        @click="frameAll"
      >
        {{ $t('keys.frame') }}
      </button>
    </div>
    <div
      ref="wrap"
      tabindex="0"
      class="cv:relative cv:min-h-[120px] cv:flex-1 cv:outline-none cv:focus-visible:ring-1 cv:focus-visible:ring-ring"
      :aria-label="$t('keys.graphLabel')"
      data-capture-wheel="true"
      @keydown.stop="key"
    >
      <canvas
        ref="canvas"
        class="cv:absolute cv:inset-0 cv:block cv:size-full cv:touch-none"
        data-part="graph-canvas"
        @pointerdown.stop="($event.currentTarget as HTMLElement).parentElement?.focus({ preventScroll: true }); ptr.down($event)"
        @pointermove="ptr.move"
        @pointerup="ptr.up"
        @pointercancel="ptr.up"
        @pointerleave="ptr.leave"
        @wheel.stop="ptr.wheel"
        @dblclick="ptr.dbl"
        @contextmenu.prevent.stop="openMenu"
      />
      <div v-if="message" class="cv:pointer-events-none cv:absolute cv:inset-0 cv:flex cv:items-center cv:justify-center cv:p-4 cv:text-center cv:text-muted-foreground" data-part="graph-message">
        {{ $t(message, { message: kd.error.value }) }}
      </div>
      <GraphMenu v-if="menu" :kd :at="menu" :disabled @close="menu = null" @frame="frameAll" />
    </div>
    <div class="cv:h-5 cv:shrink-0 cv:truncate cv:px-1.5 cv:font-mono cv:text-xs cv:leading-5 cv:text-muted-foreground" data-part="graph-readout">{{ readout }}</div>
    <div ref="probes" class="cv:hidden" aria-hidden="true">
      <i class="cv:text-foreground" /><i class="cv:text-muted-foreground" /><i class="cv:text-node-border" /><i class="cv:text-popover" />
      <i class="cv:text-input" /><i class="cv:text-primary" /><i v-for="cl in CHANNEL" :key="cl" :class="cl" />
    </div>
  </div>
</template>
