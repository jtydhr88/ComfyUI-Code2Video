<script setup lang="ts">
import { Toggle } from 'reka-ui'
import { computed, nextTick, ref, toRef, useTemplateRef } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PreviewClient } from '../../core/previewClient'
import { timecode } from '../../core/timeline'
import type { PreviewInfo } from '../../core/types'
import Icon from '../common/Icon.vue'
import { localPoint } from '../common/pointer'
import PlayerMessage from './PlayerMessage.vue'
import PointPicker from './PointPicker.vue'
import ToldList from './ToldList.vue'
import { btn } from '../common/ui'
import { usePlayer } from './usePlayer'

const props = defineProps<{
  client: PreviewClient
  info: PreviewInfo | null
  error: unknown
  busy: boolean
  range: [number, number] | null
}>()
const solo = defineModel<string | null>('solo', { required: true })
const emit = defineEmits<{ time: [t: number]; go: [node: string] }>()
const { t } = useI18n()

const stage = useTemplateRef<HTMLDivElement>('stage')
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const audio = useTemplateRef<HTMLAudioElement>('audio')
const p = usePlayer(props.client, stage, canvas, audio, {
  info: toRef(props, 'info'),
  error: toRef(props, 'error'),
  range: toRef(props, 'range'),
  solo,
  onTime: (time) => emit('time', time),
})

const notes = computed(() => (props.info?.id && !props.error ? props.info.told?.filter((x) => x.level !== 'error') ?? [] : []))
const audioSrc = computed(() => (props.info?.id && props.info.audio ? props.client.audioUrl(props.info.id) : undefined))
const soloLabel = computed(() => {
  const l = props.info?.layers.find((x) => x.path === solo.value)
  return l?.name || l?.id || l?.kind || solo.value
})
const zoomLabel = computed(() => (p.zoom.value === 'fit' ? t('composition.fit') : `${Math.round(p.zoom.value * 100)}%`))

function key (e: KeyboardEvent) {
  const k = e.key
  if (k === ' ' || k === 'k') p.toggle()
  else if (k === 'ArrowLeft') p.step(e.shiftKey ? -10 : -1)
  else if (k === 'ArrowRight') p.step(e.shiftKey ? 10 : 1)
  else if (k === 'Home') p.seek(0)
  else if (k === 'End' && props.info) p.seek(props.info.duration)
  else return
  e.preventDefault()
  e.stopPropagation()
}

function wheel (e: WheelEvent) {
  if (!(e.ctrlKey || e.altKey)) return
  e.preventDefault()
  e.stopPropagation()
  p.zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15)
}

let last: [number, number] | null = null

function down (e: PointerEvent) {
  stage.value?.focus({ preventScroll: true })
  if (p.zoom.value === 'fit' || e.button !== 0) return
  e.stopPropagation()
  stage.value!.setPointerCapture(e.pointerId)
  last = localPoint(stage.value!, e)
}

function move (e: PointerEvent) {
  if (!last) return
  const q = localPoint(stage.value!, e)
  p.panBy(q[0] - last[0], q[1] - last[1])
  last = q
}

const asked = ref<{ from: [number, number]; done: (at: [number, number] | null) => void } | null>(null)

async function pick (from: [number, number]): Promise<[number, number] | null> {
  asked.value?.done(null)
  p.pause()
  await nextTick()
  return new Promise((resolve) => {
    asked.value = { from, done: (at) => { asked.value = null; resolve(at) } }
  })
}

defineExpose({ seek: p.seek, toggle: p.toggle, pick })
</script>

<template>
  <div class="cv:flex cv:size-full cv:min-h-0 cv:flex-col">
    <div
      ref="stage"
      tabindex="0"
      data-part="stage"
      data-capture-wheel="true"
      :aria-label="$t('composition.stage')"
      :class="['cv:relative cv:min-h-16 cv:flex-1 cv:overflow-hidden cv:bg-stage cv:outline-none cv:focus-visible:ring-1 cv:focus-visible:ring-ring', p.zoom.value !== 'fit' && 'cv:cursor-grab']"
      @keydown="key"
      @wheel="wheel"
      @pointerdown="down"
      @pointermove="move"
      @pointerup="last = null"
      @pointercancel="last = null"
    >
      <canvas ref="canvas" class="cv:absolute cv:inset-0 cv:block cv:size-full cv:touch-none" />
      <div v-if="info" class="cv:pointer-events-none cv:absolute cv:top-2 cv:left-2 cv:flex cv:gap-1.5 cv:text-xs">
        <span class="cv:rounded-full cv:bg-popover/80 cv:px-2 cv:py-0.5 cv:text-foreground">{{ info.width }}×{{ info.height }} · {{ +info.fps.toFixed(3) }} fps · {{ +info.duration.toFixed(2) }}s</span>
        <span v-if="info.stale?.length" class="cv:rounded-full cv:bg-primary cv:px-2 cv:py-0.5 cv:text-primary-foreground">{{ $t('composition.stale', { n: info.stale.length }, info.stale.length) }}</span>
        <ToldList v-if="notes.length" class="cv:pointer-events-auto" :notes @go="emit('go', $event)" />
      </div>
      <div
        v-if="p.loading.value || busy"
        role="status"
        :aria-label="$t('composition.loading')"
        class="cv:absolute cv:top-2 cv:right-2 cv:size-3.5 cv:animate-spin cv:rounded-full cv:border-2 cv:border-foreground/25 cv:border-t-foreground"
      />
      <PlayerMessage v-if="p.message.value" :message="p.message.value" @chrome="p.chromeFrame" @go="emit('go', $event)" />
      <PointPicker v-if="asked" :place="p.placeOf(asked.from)" @pick="(x, y) => asked?.done(p.fractionAt(x, y))" @cancel="asked?.done(null)" />
    </div>
    <div class="cv:flex cv:h-8 cv:shrink-0 cv:items-center cv:gap-0.5 cv:overflow-hidden cv:border-t cv:border-node-border cv:px-1">
      <button type="button" :class="btn" :title="$t('composition.toStart')" :aria-label="$t('composition.toStart')" @click="p.seek(range ? range[0] : 0)">
        <Icon name="toStart" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.prevFrame')" :aria-label="$t('composition.prevFrame')" @click="p.step(-1)">
        <Icon name="stepBack" />
      </button>
      <button type="button" :class="btn" data-part="play" :title="$t('composition.playPause')" :aria-label="$t('composition.playPause')" :aria-pressed="p.playing.value" @click="p.toggle">
        <Icon :name="p.playing.value ? 'pause' : 'play'" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.nextFrame')" :aria-label="$t('composition.nextFrame')" @click="p.step(1)">
        <Icon name="stepFwd" />
      </button>
      <span class="cv:px-2 cv:font-mono cv:text-xs cv:whitespace-nowrap cv:tabular-nums" data-part="time">
        <template v-if="info">
          <b class="cv:font-semibold cv:text-foreground">{{ p.time.value.toFixed(2) }}s</b>
          <span class="cv:text-muted-foreground"> · f{{ p.frame.value }} / {{ info.frames - 1 }} · {{ timecode(p.time.value, info.fps) }}</span>
        </template>
        <span v-else class="cv:text-muted-foreground">{{ $t('composition.none') }}</span>
      </span>
      <Toggle v-model="p.loop.value" :class="btn" :title="$t('composition.loop')" :aria-label="$t('composition.loop')">
        <Icon name="loop" />
      </Toggle>
      <button
        type="button"
        :class="btn"
        :disabled="!p.hasAudio.value"
        :title="p.muted.value ? $t('composition.unmute') : $t('composition.mute')"
        :aria-label="p.muted.value ? $t('composition.unmute') : $t('composition.mute')"
        @click="p.muted.value = !p.muted.value"
      >
        <Icon :name="p.muted.value ? 'mute' : 'volume'" />
      </button>
      <span v-if="solo !== null" class="cv:inline-flex cv:h-5.5 cv:min-w-0 cv:items-center cv:gap-1 cv:rounded-full cv:border cv:border-primary/60 cv:bg-primary/20 cv:pr-0.5 cv:pl-2 cv:text-xs cv:whitespace-nowrap">
        <span class="cv:truncate">{{ $t('composition.soloChip', { name: soloLabel }) }}</span>
        <button type="button" :class="[btn, 'cv:h-4.5 cv:min-w-4.5 cv:px-0']" :title="$t('composition.showAll')" :aria-label="$t('composition.showAll')" @click="solo = null">
          <Icon name="close" />
        </button>
      </span>
      <span class="cv:flex-1" />
      <button type="button" :class="btn" :title="$t('composition.zoomOut')" :aria-label="$t('composition.zoomOut')" @click="p.zoomBy(1 / 1.25)">
        <Icon name="zoomOut" />
      </button>
      <span class="cv:min-w-10 cv:text-center cv:font-mono cv:text-xs cv:text-muted-foreground">{{ zoomLabel }}</span>
      <button type="button" :class="btn" :title="$t('composition.zoomIn')" :aria-label="$t('composition.zoomIn')" @click="p.zoomBy(1.25)">
        <Icon name="zoomIn" />
      </button>
      <button type="button" :class="btn" :title="$t('composition.actualPixels')" @click="p.setZoom(1)">
        1:1
      </button>
      <button type="button" :class="btn" :title="$t('composition.fitView')" :aria-label="$t('composition.fitView')" @click="p.setZoom('fit')">
        <Icon name="fit" />
      </button>
    </div>
    <audio ref="audio" :src="audioSrc" preload="auto" />
  </div>
</template>
