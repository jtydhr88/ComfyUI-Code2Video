<script setup lang="ts">
import { ContextMenuContent, ContextMenuItem, ContextMenuLabel, ContextMenuPortal, ContextMenuRoot, ContextMenuSeparator, ContextMenuTrigger, Toggle } from 'reka-ui'
import { computed, shallowRef, toRef, useTemplateRef, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'

import { type Bar, moveRange, round6, type TimelineModel, trimEndRange, trimStartRange } from '../../core/timeline'
import type { Hit, TimelineMarker } from '../../core/timelineView'
import type { EditBatch } from '../../core/types'
import type { Envelope } from '../../core/waveform'
import { canvasTheme, fitCanvas } from './colors'
import Icon from '../common/Icon.vue'
import { drawTimeline } from './timelineDraw'
import TimelineHeads from './TimelineHeads.vue'
import { btn, sep } from '../common/ui'
import type { Thumbs } from './useMedia'
import { useTimeline } from './useTimeline'
import { useTimelinePointer } from './useTimelinePointer'

const props = defineProps<{
  model: TimelineModel | null
  time: number
  markers: TimelineMarker[]
  mix: Envelope | null
  tracks: (Envelope | null)[]
  thumbs: Thumbs | null
  canReorder: (parent: string | null) => boolean
}>()
const solo = defineModel<string | null>('solo', { required: true })
const range = defineModel<[number, number] | null>('range', { required: true })
const emit = defineEmits<{
  seek: [t: number, transient: boolean]
  change: [batch: EditBatch, transient: boolean]
  reorder: [parent: string | null, order: number[], label: string]
  open: [bar: Bar]
  togglePlay: []
  undo: []
  redo: []
}>()
const { t } = useI18n()

const tracksEl = useTemplateRef<HTMLDivElement>('tracksEl')
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const time = toRef(props, 'time')
const markers = toRef(props, 'markers')

const tl = useTimeline(tracksEl, { model: toRef(props, 'model'), time, solo, range, mix: toRef(props, 'mix'), thumbs: toRef(props, 'thumbs') }, {
  seek: (tt, tr) => emit('seek', tt, tr),
  change: (b, tr) => emit('change', b, tr),
  range: (r) => { range.value = r },
  solo: (p) => { solo.value = p },
})
const ptr = useTimelinePointer(canvas, tl, time, markers, {
  seek: (tt, tr) => emit('seek', tt, tr),
  change: (b, tr) => emit('change', b, tr),
  open: (b) => emit('open', b),
  togglePlay: () => emit('togglePlay'),
  undo: () => emit('undo'),
  redo: () => emit('redo'),
})

watchEffect(() => {
  const c = canvas.value
  const ctx = c?.getContext('2d')
  if (!c || !ctx || !tl.width.value) return
  const { w, h } = fitCanvas(c, ctx)
  drawTimeline(ctx, w, h, {
    model: tl.model.value, rows: tl.rows.value, view: tl.view.value, top: tl.top.value, scrollY: tl.scrollY.value, time: props.time,
    selected: tl.selected.value, solo: solo.value, range: range.value, markers: props.markers, guide: tl.guide.value,
    hoverBar: ptr.hoverBar.value, box: ptr.box.value, mix: props.mix, tracks: props.tracks, thumbs: props.thumbs,
  }, canvasTheme(c))
}, { flush: 'post' })

const info = computed(() => {
  const m = tl.model.value
  if (!m) return ''
  const b = tl.selectedBar.value
  return b ? `${b.label}: ${b.start.toFixed(2)}s → ${b.end.toFixed(2)}s (${(b.end - b.start).toFixed(2)}s)` : `${m.duration.toFixed(2)}s · ${+m.fps.toFixed(3)} fps`
})

const menu = shallowRef<{ hit: Hit | null; t: number }>({ hit: null, t: 0 })
const menuBar = computed(() => menu.value.hit?.bar ?? null)

function contextMenu (e: MouseEvent) {
  menu.value = ptr.at(e)
  const b = menu.value.hit?.bar
  if (b && !tl.selected.value.has(b.path)) tl.select([b.path])
}

function barAction (kind: 'move' | 'start' | 'end') {
  const b = menuBar.value
  const m = tl.model.value
  if (!b || !m) return
  const now = props.time
  const ch = kind === 'move' ? moveRange(b, now - b.start, m.fps) : kind === 'start' ? trimStartRange(b, now, m.fps) : trimEndRange(b, now, m.fps)
  tl.commitChanges([ch], kind, t(kind === 'move' ? 'composition.moveLabel' : 'composition.trimLabel', { name: b.label }))
}

const item = 'cv:flex cv:h-7 cv:cursor-pointer cv:items-center cv:rounded-sm cv:px-2 cv:text-xs cv:text-foreground cv:outline-none cv:select-none cv:data-[disabled]:cursor-default cv:data-[disabled]:opacity-45 cv:data-[highlighted]:bg-accent'
</script>

<template>
  <div class="cv:flex cv:size-full cv:min-h-0 cv:flex-col" data-capture-wheel="true" @wheel="ptr.wheel">
    <div class="cv:flex cv:h-8 cv:shrink-0 cv:items-center cv:gap-0.5 cv:overflow-hidden cv:border-b cv:border-node-border cv:px-1">
      <Toggle v-model="tl.snap.value" :class="btn" data-part="snap" :title="$t('composition.snap')" :aria-label="$t('composition.snap')">
        <Icon name="magnet" />
      </Toggle>
      <button type="button" :class="btn" :title="$t('composition.undo')" :aria-label="$t('composition.undo')" @click="emit('undo')">
        <Icon name="undo" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.redo')" :aria-label="$t('composition.redo')" @click="emit('redo')">
        <Icon name="redo" />
      </button>
      <span :class="sep" />
      <button type="button" :class="btn" :title="$t('composition.tlZoomOut')" :aria-label="$t('composition.tlZoomOut')" @click="tl.zoomAround(tl.timeX(time), 1.4)">
        <Icon name="zoomOut" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.tlZoomIn')" :aria-label="$t('composition.tlZoomIn')" @click="tl.zoomAround(tl.timeX(time), 1 / 1.4)">
        <Icon name="zoomIn" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.showWhole')" :aria-label="$t('composition.showWhole')" @click="tl.fit()">
        <Icon name="fit" />
      </button>
      <span :class="sep" />
      <button type="button" :class="btn" data-part="range-in" :title="$t('composition.rangeInTitle')" @click="tl.rangeEdge(0)">
        {{ $t('composition.rangeIn') }}
      </button>
      <button type="button" :class="btn" data-part="range-out" :title="$t('composition.rangeOutTitle')" @click="tl.rangeEdge(1)">
        {{ $t('composition.rangeOut') }}
      </button>
      <button type="button" :class="btn" :disabled="!range" :title="$t('composition.rangeClearTitle')" @click="tl.setRange(null)">
        {{ $t('composition.rangeClear') }}
      </button>
    </div>
    <div class="cv:flex cv:min-h-0 cv:flex-1">
      <TimelineHeads :tl :solo :can-reorder @reorder="(p, o, l) => emit('reorder', p, o, l)" />
      <ContextMenuRoot :modal="false">
        <ContextMenuTrigger as-child>
          <div
            ref="tracksEl"
            tabindex="0"
            data-part="tracks"
            :aria-label="$t('composition.tracks')"
            class="cv:relative cv:min-w-0 cv:flex-1 cv:outline-none cv:focus-visible:ring-1 cv:focus-visible:ring-ring"
            @keydown="ptr.key"
            @contextmenu.stop="contextMenu"
          >
            <canvas
              ref="canvas"
              class="cv:absolute cv:inset-0 cv:block cv:size-full cv:touch-none"
              :style="{ cursor: ptr.cursor.value }"
              @pointerdown.stop="tracksEl?.focus({ preventScroll: true }); ptr.down($event)"
              @pointermove="ptr.move"
              @pointerup="ptr.up"
              @pointercancel="ptr.up"
              @pointerleave="ptr.leave"
              @dblclick="ptr.dbl"
            />
            <div
              v-if="ptr.tip.value"
              role="tooltip"
              class="cv:pointer-events-none cv:absolute cv:z-10 cv:rounded-md cv:bg-popover cv:px-1.75 cv:py-0.75 cv:font-mono cv:text-xs cv:whitespace-nowrap cv:text-foreground cv:shadow-md"
              :style="{ left: `${Math.min(tl.width.value - 160, Math.max(4, ptr.tip.value.x + 12))}px`, top: `${Math.max(2, ptr.tip.value.y - 26)}px` }"
            >
              {{ ptr.tip.value.text }}
            </div>
            <div v-if="!tl.model.value" class="cv:pointer-events-none cv:absolute cv:inset-0 cv:flex cv:items-center cv:justify-center cv:text-xs cv:text-muted-foreground">
              {{ $t('composition.empty') }}
            </div>
          </div>
        </ContextMenuTrigger>
        <ContextMenuPortal>
          <ContextMenuContent
            class="cv:z-[10000] cv:min-w-44 cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-1 cv:shadow-lg"
            @keydown.stop
            @pointerdown.stop
          >
            <template v-if="menuBar">
              <ContextMenuLabel class="cv:px-2 cv:py-1 cv:text-xs cv:text-muted-foreground">
                {{ menuBar.label }}
              </ContextMenuLabel>
              <ContextMenuItem :class="item" :disabled="!menuBar.canMove" @select="barAction('move')">
                {{ $t('composition.menuMove') }}
              </ContextMenuItem>
              <ContextMenuItem :class="item" :disabled="!menuBar.canTrimStart || time >= menuBar.end" @select="barAction('start')">
                {{ $t('composition.menuTrimStart') }}
              </ContextMenuItem>
              <ContextMenuItem :class="item" :disabled="!menuBar.canTrimEnd || time <= menuBar.start" @select="barAction('end')">
                {{ $t('composition.menuTrimEnd') }}
              </ContextMenuItem>
              <ContextMenuItem v-if="menuBar.depth === 0" :class="item" @select="tl.toggleSolo(menuBar.path)">
                {{ solo === menuBar.path ? $t('composition.showAll') : $t('composition.menuSolo') }}
              </ContextMenuItem>
              <ContextMenuItem :class="item" @select="emit('open', menuBar)">
                {{ $t('composition.menuSelectNode') }}
              </ContextMenuItem>
              <ContextMenuSeparator class="cv:my-1 cv:h-px cv:bg-node-border" />
            </template>
            <ContextMenuItem :class="item" :disabled="!tl.model.value" @select="tl.setRange([round6(menu.t), range?.[1] ?? tl.model.value!.duration])">
              {{ $t('composition.menuRangeStart') }}
            </ContextMenuItem>
            <ContextMenuItem :class="item" :disabled="!tl.model.value" @select="tl.setRange([range?.[0] ?? 0, round6(menu.t)])">
              {{ $t('composition.menuRangeEnd') }}
            </ContextMenuItem>
            <ContextMenuItem :class="item" :disabled="!range" @select="tl.setRange(null)">
              {{ $t('composition.rangeClearTitle') }}
            </ContextMenuItem>
            <ContextMenuSeparator class="cv:my-1 cv:h-px cv:bg-node-border" />
            <ContextMenuItem :class="item" @select="tl.fit()">
              {{ $t('composition.showWhole') }}
            </ContextMenuItem>
          </ContextMenuContent>
        </ContextMenuPortal>
      </ContextMenuRoot>
    </div>
    <div class="cv:flex cv:h-5 cv:shrink-0 cv:items-center cv:border-t cv:border-node-border cv:px-2 cv:font-mono cv:text-xs cv:text-muted-foreground" data-part="tl-info">
      <span class="cv:truncate">{{ info }}</span>
    </div>
  </div>
</template>
