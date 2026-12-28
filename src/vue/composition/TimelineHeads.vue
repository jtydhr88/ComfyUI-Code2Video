<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Bar } from '../../core/timeline'
import { reorderOrder, ROW, type Row } from '../../core/timelineView'
import { kindColor } from './colors'
import Icon from '../common/Icon.vue'
import { localPoint } from '../common/pointer'
import { btn } from '../common/ui'
import type { TimelineState } from './useTimeline'

const { tl, solo, canReorder } = defineProps<{
  tl: TimelineState
  solo: string | null
  canReorder: (parent: string | null) => boolean
}>()
const emit = defineEmits<{ reorder: [parent: string | null, order: number[], label: string] }>()
const { t } = useI18n()

const drop = ref<{ path: string; after: boolean } | null>(null)
let drag: { bar: Bar; y0: number; active: boolean } | null = null
const list = ref<HTMLDivElement>()
const panel = ref<HTMLDivElement>()

function barTitle (b: Bar) {
  return `${b.label} · ${b.kind} · ${b.start.toFixed(2)}–${b.end.toFixed(2)}s${b.layer.source ? ` · ${t('composition.node', { id: b.layer.source.node })}` : ''}`
}

function derivedTitle (b: Bar) {
  const src = b.layer.source!
  const off = src.start?.offset ?? 0
  const scale = src.duration?.scale
  return [
    t('composition.derivedBy', { nodes: src.derived_by.join(', ') || src.node }),
    Math.abs(off) > 1e-9 ? t('composition.derivedOffset', { off: `${off > 0 ? '+' : ''}${+off.toFixed(3)}` }) : '',
    scale && scale !== 1 ? t('composition.derivedScale', { scale: +scale.toFixed(3) }) : '',
    t('composition.derivedWrites', { node: src.start?.node ?? src.node }),
  ].filter(Boolean).join(' ')
}

const heads = computed(() => tl.rows.value.map((r: Row) => ({ r, key: r.bar?.path ?? (r.audio ? `a${r.audio.index}` : 'mix') })))

function down (e: PointerEvent, b: Bar) {
  if (e.button !== 0) return
  e.stopPropagation()
  panel.value?.focus({ preventScroll: true })
  tl.toggleSelect(b.path, e.shiftKey || e.ctrlKey || e.metaKey)
  if (!canReorder(b.parent)) return
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  drag = { bar: b, y0: localPoint(list.value!, e)[1], active: false }
}

function move (e: PointerEvent) {
  if (!drag) return
  const ly = localPoint(list.value!, e)[1]
  if (!drag.active && Math.abs(ly - drag.y0) < 4) return
  drag.active = true
  const y = ly + tl.scrollY.value
  const siblings = tl.rows.value.filter((r) => r.bar && r.bar.parent === drag!.bar.parent)
  let best = siblings[0]
  for (const r of siblings) if (y >= r.y - ROW / 2) best = r
  drop.value = { path: best.bar!.path, after: y > best.y + best.h / 2 }
}

function up () {
  const d = drag, target = drop.value
  drag = null
  drop.value = null
  if (!d?.active || !target || !tl.model.value) return
  const kids = tl.model.value.bars.filter((x) => x.parent === d.bar.parent).map((x) => x.path)
  const order = reorderOrder(kids, d.bar.path, target.path, target.after)
  if (order) emit('reorder', d.bar.parent, order, t('composition.reorderLabel', { name: d.bar.label }))
}
</script>

<template>
  <div ref="panel" tabindex="-1" class="cv:flex cv:w-43 cv:shrink-0 cv:flex-col cv:border-r cv:border-node-border cv:outline-none" data-part="heads">
    <div
      class="cv:flex cv:shrink-0 cv:items-center cv:border-b cv:border-node-border cv:px-1.5 cv:text-xs cv:text-muted-foreground"
      :style="{ height: `${tl.top.value}px` }"
    >
      {{ tl.model.value ? $t('composition.layerCount', { n: tl.model.value.bars.length }, tl.model.value.bars.length) : '' }}
    </div>
    <div ref="list" class="cv:relative cv:min-h-0 cv:flex-1 cv:overflow-hidden">
      <div class="cv:absolute cv:inset-x-0 cv:top-0" :style="{ transform: `translateY(${-tl.scrollY.value}px)` }">
      <div
        v-for="{ r, key } in heads"
        :key
        :class="[
          'cv:absolute cv:inset-x-0 cv:flex cv:items-center cv:gap-1 cv:border-b cv:border-node-border/50 cv:pr-1 cv:text-xs cv:whitespace-nowrap',
          r.bar && tl.selected.value.has(r.bar.path) && 'cv:bg-primary/15',
          r.bar && drop?.path === r.bar.path && (drop.after ? 'cv:shadow-[inset_0_-2px_0_var(--primary,#3b8cff)]' : 'cv:shadow-[inset_0_2px_0_var(--primary,#3b8cff)]'),
          r.bar ? 'cv:cursor-default cv:text-node-foreground' : 'cv:text-muted-foreground',
        ]"
        :style="{ top: `${r.y}px`, height: `${r.h}px`, paddingLeft: `${r.bar ? 4 + r.bar.depth * 12 : r.audio ? 22 : 8}px` }"
        :data-path="r.bar?.path"
        @pointerdown="r.bar && down($event, r.bar)"
        @pointermove="move"
        @pointerup="up"
        @pointercancel="up"
      >
        <template v-if="r.bar">
          <button
            type="button"
            :class="['cv:inline-flex cv:size-3.5 cv:shrink-0 cv:items-center cv:justify-center cv:text-muted-foreground cv:transition-transform', r.bar.children.length ? 'cv:cursor-pointer' : 'cv:invisible', !tl.collapsed.value.has(r.bar.path) && 'cv:rotate-90']"
            :aria-label="$t('composition.expand')"
            :aria-expanded="!tl.collapsed.value.has(r.bar.path)"
            @pointerdown.stop
            @click="tl.toggleCollapse(r.bar.path)"
          >
            <Icon name="chevron" />
          </button>
          <span class="cv:my-1.25 cv:mr-0.5 cv:w-1 cv:self-stretch cv:rounded-xs" :style="{ background: kindColor(r.bar.kind) }" />
          <span class="cv:min-w-0 cv:flex-1 cv:truncate" :title="barTitle(r.bar)">{{ r.bar.label }}</span>
          <span v-if="r.bar.locked" class="cv:inline-flex cv:text-muted-foreground" :title="r.bar.locked"><Icon name="lock" /></span>
          <span v-else-if="r.bar.derived" class="cv:inline-flex cv:text-muted-foreground" :title="derivedTitle(r.bar)"><Icon name="link" /></span>
          <span v-if="r.bar.stale" class="cv:inline-flex cv:text-muted-foreground" :title="$t('composition.staleLayer')"><Icon name="warn" /></span>
          <button
            v-if="r.bar.depth === 0"
            type="button"
            :class="[btn, 'cv:h-5 cv:min-w-5 cv:px-0', solo === r.bar.path ? 'cv:opacity-100' : 'cv:opacity-55']"
            :data-state="solo === r.bar.path ? 'on' : 'off'"
            :aria-pressed="solo === r.bar.path"
            :title="$t('composition.solo')"
            :aria-label="$t('composition.solo')"
            @pointerdown.stop
            @click="tl.toggleSolo(r.bar.path)"
          >
            <Icon name="solo" />
          </button>
        </template>
        <template v-else-if="r.type === 'mix'">
          <Icon name="volume" />
          <span class="cv:truncate">{{ $t('composition.mix') }}</span>
        </template>
        <template v-else-if="r.audio">
          <span class="cv:my-1.25 cv:mr-0.5 cv:w-1 cv:self-stretch cv:rounded-xs" :style="{ background: kindColor('audio') }" />
          <span class="cv:min-w-0 cv:flex-1 cv:truncate">{{ r.audio.label }}</span>
          <span v-if="!r.audio.canMove" class="cv:inline-flex" :title="$t('composition.audioLocked')"><Icon name="lock" /></span>
        </template>
        </div>
      </div>
    </div>
  </div>
</template>
