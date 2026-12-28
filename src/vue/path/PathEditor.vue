<script setup lang="ts">
import { refDebounced } from '@vueuse/core'
import { SliderRange, SliderRoot, SliderThumb, SliderTrack, Toggle, ToggleGroupItem, ToggleGroupRoot } from 'reka-ui'
import { computed, reactive, ref, watch } from 'vue'

import { type Contour, fmtCoord } from '../../core/path'
import { isClosed, loadState, type PathMode, type PathValue, removeSel, setClosed, setMode, shapeOf, stateValue, toggleSmooth } from '../../core/pathEdit'
import { arcTable, motionProgress, pointAtProgress } from '../../core/pathGeometry'
import Icon from '../common/Icon.vue'
import Tip from '../common/Tip.vue'
import { field, iconBtn, label, sep } from '../common/ui'
import PathImport from './PathImport.vue'
import PathStage from './PathStage.vue'
import type { PathStageInfo } from './types'

const { value, name = 'path', pointsMode = false, stage, disabled = false } = defineProps<{
  value: PathValue
  name?: string
  pointsMode?: boolean
  stage?: PathStageInfo
  disabled?: boolean
}>()
const emit = defineEmits<{ change: [value: PathValue, transient: boolean] }>()

const first = loadState(value, pointsMode)
const state = reactive(first.state)
const error = ref(first.error)
let last = JSON.stringify(value)

watch(() => value, (v) => {
  const key = JSON.stringify(v)
  if (key === last) return
  last = key
  const r = loadState(v, pointsMode)
  Object.assign(state, r.state)
  error.value = r.error
}, { deep: true })

function commit (transient: boolean) {
  const v = stateValue(state)
  last = JSON.stringify(v)
  error.value = null
  emit('change', v, transient)
}

const W = computed(() => stage?.width || 1920)
const H = computed(() => stage?.height || 1080)
const shape = computed(() => shapeOf(state))
const written = computed(() => {
  const v = stateValue(state)
  return state.mode === 'points' ? v.points : v.path
})

const time = ref([0])
const settled = refDebounced(computed(() => time.value[0]), 80)
const duration = computed(() => stage?.duration ?? 0)
const image = computed(() => stage?.frameUrl?.(settled.value) ?? null)
const marker = computed(() => {
  const m = stage?.motion
  if (!m) return null
  return pointAtProgress(arcTable(shape.value, W.value, H.value), motionProgress(m, time.value[0]), W.value, H.value)
})

const mode = computed({
  get: () => state.mode,
  set: (m: PathMode | undefined) => {
    if (!m) return
    setMode(state, m)
    commit(false)
  },
})
const closed = computed({
  get: () => isClosed(state),
  set: (v: boolean) => {
    setClosed(state, v)
    commit(false)
  },
})
const smoothCurve = computed({
  get: () => state.smooth,
  set: (v: boolean) => {
    state.smooth = v
    commit(false)
  },
})
const selAnchor = computed(() => (state.sel && state.mode === 'bezier' ? state.contours[state.sel.c]?.anchors[state.sel.k] ?? null : null))
const selPos = computed(() => {
  const s = state.sel
  if (!s) return null
  return state.mode === 'points' ? state.pts[s.k] ?? null : state.contours[s.c]?.anchors[s.k]?.p ?? null
})

function smoothPoint () {
  if (!state.sel) return
  toggleSmooth(state, state.sel)
  commit(false)
}

function remove () {
  removeSel(state)
  commit(false)
}

function onImport (c: Contour[]) {
  state.mode = 'bezier'
  state.contours = c
  state.sel = null
  commit(false)
}
</script>

<template>
  <div class="cv:flex cv:min-h-0 cv:w-full cv:flex-1 cv:flex-col cv:gap-1.5 cv:text-xs cv:text-node-foreground">
    <div :class="field" data-part="path-toolbar">
      <span :class="label">{{ name }}</span>
      <span class="cv:min-w-2 cv:flex-1" />
      <ToggleGroupRoot
        v-if="pointsMode"
        v-model="mode"
        type="single"
        :disabled
        :aria-label="$t('pathEditor.modes')"
        class="cv:flex cv:shrink-0"
      >
        <Tip :text="$t('pathEditor.pointsTitle')">
          <ToggleGroupItem value="points" :class="iconBtn" :aria-label="$t('pathEditor.points')">
            <Icon name="points" />
          </ToggleGroupItem>
        </Tip>
        <Tip :text="$t('pathEditor.bezierTitle')">
          <ToggleGroupItem value="bezier" :class="iconBtn" :aria-label="$t('pathEditor.bezier')">
            <Icon name="bezier" />
          </ToggleGroupItem>
        </Tip>
      </ToggleGroupRoot>
      <span v-if="pointsMode" :class="sep" />
      <Tip v-if="state.mode === 'points'" :text="$t('pathEditor.smoothTitle')">
        <Toggle v-model="smoothCurve" :disabled :class="iconBtn" :aria-label="$t('pathEditor.smooth')">
          <Icon name="smooth" />
        </Toggle>
      </Tip>
      <Tip :text="$t('pathEditor.closedTitle')">
        <Toggle v-model="closed" :disabled :class="iconBtn" :aria-label="$t('pathEditor.closed')">
          <Icon name="closed" />
        </Toggle>
      </Tip>
      <Tip v-if="state.mode === 'bezier'" :text="$t('pathEditor.smoothPointTitle')">
        <Toggle
          :model-value="!!selAnchor?.smooth"
          :disabled="disabled || !selAnchor"
          :class="iconBtn"
          :aria-label="$t('pathEditor.smoothPoint')"
          @update:model-value="smoothPoint"
        >
          <Icon name="anchor" />
        </Toggle>
      </Tip>
      <Tip :text="$t('pathEditor.deleteTitle')">
        <button type="button" :class="iconBtn" :disabled="disabled || !state.sel" :aria-label="$t('pathEditor.delete')" @click="remove">
          <Icon name="trash" />
        </button>
      </Tip>
      <PathImport :width="W" :height="H" :disabled class="cv:mr-0.5" @import="onImport" />
    </div>
    <PathStage :state :shape :aspect="W / H" :image :marker :disabled @edit="commit" />
    <div v-if="duration > 0" class="cv:flex cv:items-center cv:gap-2">
      <SliderRoot
        v-model="time"
        :min="0"
        :max="duration"
        :step="0.01"
        class="cv:relative cv:flex cv:h-4 cv:flex-1 cv:touch-none cv:items-center"
      >
        <SliderTrack class="cv:relative cv:h-1 cv:grow cv:rounded-full cv:bg-accent">
          <SliderRange class="cv:absolute cv:h-full cv:rounded-full cv:bg-primary" />
        </SliderTrack>
        <SliderThumb class="cv:block cv:size-3 cv:rounded-full cv:bg-foreground cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none" :aria-label="$t('pathEditor.time')" />
      </SliderRoot>
      <span class="cv:w-14 cv:text-right cv:font-mono cv:text-muted-foreground cv:tabular-nums">{{ time[0].toFixed(2) }} s</span>
    </div>
    <div v-if="selPos" class="cv:font-mono cv:text-muted-foreground cv:tabular-nums" data-part="path-selection">
      {{ fmtCoord(selPos[0], 3) }}, {{ fmtCoord(selPos[1], 3) }}
    </div>
    <div v-if="stage?.note" class="cv:text-muted-foreground">
      {{ stage.note }}
    </div>
    <div v-if="error" class="cv:text-destructive" role="alert">
      {{ error }}
    </div>
    <div v-else class="cv:truncate cv:font-mono cv:text-muted-foreground cv:select-text" :title="written" data-part="path-value">
      {{ written || $t('pathEditor.hint') }}
    </div>
  </div>
</template>
