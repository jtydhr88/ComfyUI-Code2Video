<script setup lang="ts">
import { ToggleGroupItem, ToggleGroupRoot } from 'reka-ui'
import { computed, ref, shallowRef, watch } from 'vue'

import { type Fill, formatFill, type Gradient, gradientCss, parseFill } from '../../core/gradient'
import { addStop, FILL_KINDS, type FillKind, fillKind, moveStop, removeStop, resortStops, reverseStops, withKind } from '../../core/fillEdit'
import { ANY } from '../../core/scrub'
import ColorPanel from '../common/ColorPanel.vue'
import ScrubNumber from '../common/ScrubNumber.vue'
import { tab as btn } from '../common/ui'
import { CHECKER } from './checker'
import GradientBar from './GradientBar.vue'

const { value, allowSolid = true } = defineProps<{ value: string; allowSolid?: boolean }>()
const emit = defineEmits<{ change: [text: string, transient: boolean] }>()

const fill = shallowRef<Fill>(parseFill(value))
const sel = ref(0)
let last = value

watch(() => value, (v) => {
  if (v === last) return
  last = v
  fill.value = parseFill(v)
  if (fill.value.kind === 'gradient' && sel.value >= fill.value.gradient.stops.length) sel.value = 0
})

function write (f: Fill, transient: boolean) {
  fill.value = f
  last = formatFill(f)
  emit('change', last, transient)
}

const grad = computed<Gradient | null>(() => (fill.value.kind === 'gradient' ? fill.value.gradient : null))
const kinds = computed(() => (allowSolid ? FILL_KINDS : FILL_KINDS.filter((k) => k !== 'solid')))

function setGradient (g: Gradient, transient: boolean) {
  if (fill.value.kind === 'gradient') write({ ...fill.value, gradient: g }, transient)
}

const kind = computed({
  get: () => fillKind(fill.value),
  set: (k: FillKind | undefined) => {
    if (!k) return
    sel.value = 0
    write(withKind(fill.value, k), false)
  },
})

const color = computed(() => (fill.value.kind === 'solid' ? fill.value.color : grad.value?.stops[sel.value]?.color ?? '#ffffff'))

function setColor (c: string, transient: boolean) {
  if (fill.value.kind === 'solid') write({ kind: 'solid', color: c }, transient)
  else if (grad.value) setGradient({ ...grad.value, stops: grad.value.stops.map((s, i) => (i === sel.value ? { ...s, color: c } : s)) }, transient)
}

const stopPercent = computed(() => Math.round((grad.value?.stops[sel.value]?.offset ?? 0) * 100))

function setStopPercent (v: number, transient: boolean) {
  if (!grad.value) return
  const g = moveStop(grad.value, sel.value, v / 100)
  if (transient) { setGradient(g, true); return }
  const r = resortStops(g, sel.value)
  sel.value = r.index
  setGradient(r.gradient, false)
}

function onRelease (i: number, moved: boolean, remove: boolean) {
  if (!grad.value) return
  if (remove) { drop(i); return }
  if (!moved) return
  const r = resortStops(grad.value, i)
  sel.value = r.index
  setGradient(r.gradient, false)
}

function onAdd (offset: number) {
  if (!grad.value) return
  const r = addStop(grad.value, offset)
  sel.value = r.index
  setGradient(r.gradient, false)
}

function drop (i: number) {
  if (!grad.value || grad.value.stops.length <= 2) return
  const r = removeStop(grad.value, i)
  sel.value = r.index
  setGradient(r.gradient, false)
}

function setGeo (key: 'angle' | 'cx' | 'cy', v: number, transient: boolean) {
  if (grad.value) setGradient({ ...grad.value, [key]: v }, transient)
}

function key (e: KeyboardEvent) {
  if ((e.key === 'Delete' || e.key === 'Backspace') && !(e.target as HTMLElement).closest('input')) {
    e.preventDefault()
    drop(sel.value)
  }
}

const preview = computed(() => ({ backgroundImage: `${grad.value ? gradientCss(grad.value) : 'none'}, ${CHECKER}`, backgroundSize: 'auto, 10px 10px' }))
</script>

<template>
  <div class="cv:flex cv:w-[452px] cv:flex-col cv:gap-2 cv:text-xs cv:text-foreground" data-part="fill-editor" @keydown="key">
    <ToggleGroupRoot v-model="kind" type="single" :aria-label="$t('fill.kind')" class="cv:flex cv:self-start cv:rounded-sm cv:bg-accent/40 cv:p-0.5">
      <ToggleGroupItem v-for="k in kinds" :key="k" :value="k" :class="btn">
        {{ $t(`fill.${k}`) }}
      </ToggleGroupItem>
    </ToggleGroupRoot>
    <div class="cv:flex cv:gap-3">
      <ColorPanel :model-value="color" @update:model-value="setColor($event, true)" @commit="setColor($event, false)" />
      <div v-if="grad" class="cv:flex cv:min-w-0 cv:flex-1 cv:flex-col cv:gap-2">
        <div class="cv:h-14 cv:w-14 cv:rounded-md cv:border cv:border-node-border" :style="preview" data-part="fill-preview" />
        <GradientBar
          :gradient="grad"
          :selected="sel"
          @select="sel = $event"
          @move="(i, o) => setGradient(moveStop(grad!, i, o), true)"
          @release="onRelease"
          @add="onAdd"
        />
        <div class="cv:flex cv:items-center cv:gap-1.5">
          <ScrubNumber
            :model-value="stopPercent"
            :label="$t('fill.at')"
            unit="%"
            :min="0"
            :max="100"
            :step="1"
            :precision="0"
            class="cv:w-24"
            @update:model-value="setStopPercent($event, true)"
            @commit="setStopPercent($event, false)"
          />
          <button type="button" :class="btn" :disabled="grad.stops.length <= 2" :title="$t('fill.removeStopTitle')" @click="drop(sel)">
            {{ $t('fill.removeStop') }}
          </button>
        </div>
        <div class="cv:flex cv:flex-wrap cv:items-center cv:gap-1.5">
          <ScrubNumber
            v-if="grad.type !== 'radial'"
            :model-value="grad.angle"
            :label="$t('fill.angle')"
            unit="°"
            :step="1"
            :precision="0"
            class="cv:w-24"
            @update:model-value="setGeo('angle', $event, true)"
            @commit="setGeo('angle', $event, false)"
          />
          <template v-if="grad.type !== 'linear'">
            <ScrubNumber
              v-for="c in (['cx', 'cy'] as const)"
              :key="c"
              :model-value="grad[c]"
              :label="c"
              :min="0"
              :max="1"
              :accepts="ANY"
              :step="0.01"
              class="cv:w-24"
              @update:model-value="setGeo(c, $event, true)"
              @commit="setGeo(c, $event, false)"
            />
          </template>
          <button type="button" :class="btn" :title="$t('fill.reverseTitle')" @click="setGradient(reverseStops(grad), false)">
            {{ $t('fill.reverse') }}
          </button>
        </div>
        <div class="cv:text-muted-foreground">
          {{ $t('fill.hint') }}
        </div>
      </div>
    </div>
  </div>
</template>
