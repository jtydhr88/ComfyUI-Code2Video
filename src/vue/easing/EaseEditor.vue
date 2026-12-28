<script setup lang="ts">
import { ToggleGroupItem, ToggleGroupRoot } from 'reka-ui'
import { computed, ref, shallowRef, watch } from 'vue'

import { type Bezier, type Easing, easingBezier, fmtNum, formatEasing, parseEasing, parseSpring, parseSteps } from '../../core/easing'
import { EASE_MODES, type EaseMode, easeMode, enterMode, springText, stepsText } from '../../core/easeEdit'
import { cn } from '../cn'
import ScrubNumber from '../common/ScrubNumber.vue'
import { tab as btn, input } from '../common/ui'
import EaseCurve from './EaseCurve.vue'
import EasePresets from './EasePresets.vue'

const { value, presets, parametric = true, defaultLabel } = defineProps<{
  value: Easing | null
  presets?: string[]
  parametric?: boolean
  defaultLabel?: string
}>()
const emit = defineEmits<{ change: [value: Easing, transient: boolean] }>()

const cur = shallowRef<Easing | null>(value)
const mode = ref<EaseMode>(easeMode(value))
const bezierDraft = ref<string | null>(null)
const bezierBad = ref(false)

watch(() => value, (v) => {
  if (JSON.stringify(v) === JSON.stringify(cur.value)) return
  cur.value = v
  mode.value = easeMode(v)
})

function set (e: Easing, transient: boolean) {
  cur.value = e
  emit('change', e, transient)
}

const tab = computed({
  get: () => mode.value,
  set: (m: EaseMode | undefined) => {
    if (!m || m === mode.value) return
    mode.value = m
    const e = enterMode(m, cur.value)
    if (e != null) set(e, false)
  },
})

const handles = computed<Bezier | null>(() => (parametric && (mode.value === 'preset' || mode.value === 'bezier') ? easingBezier(cur.value) : null))

function onDrag (bz: Bezier, final: boolean) {
  mode.value = 'bezier'
  set(bz, !final)
}

const bezierText = computed(() => (easingBezier(cur.value) ?? [0.42, 0, 0.58, 1]).map((v) => fmtNum(+v.toFixed(3))).join(', '))

function commitBezier () {
  if (bezierDraft.value === null) return
  try {
    const e = parseEasing(`bezier(${bezierDraft.value})`)
    bezierBad.value = false
    bezierDraft.value = null
    set(e, false)
  } catch { bezierBad.value = true }
}

const steps = computed(() => (typeof cur.value === 'string' && parseSteps(cur.value)) || { n: 4, start: false })
const spring = computed(() => (typeof cur.value === 'string' && parseSpring(cur.value)) || { k: 170, c: 12, m: 1 })
const SPRING_FIELDS = [
  { key: 'k', least: 1e-6, min: 1, max: 2000, step: 1 },
  { key: 'c', least: 0, min: 0, max: 200, step: 0.5 },
  { key: 'm', least: 1e-6, min: 0.05, max: 20, step: 0.05 },
] as const

function setSpring (key: 'k' | 'c' | 'm', v: number, transient: boolean) {
  const s = { ...spring.value, [key]: v }
  set(springText(s.k, s.c, s.m), transient)
}

const name = computed(() => (cur.value == null ? defaultLabel ?? 'default' : formatEasing(cur.value) ?? 'curve'))
const field = cn(input, 'cv:font-mono')
</script>

<template>
  <div class="cv:flex cv:gap-2.5 cv:text-xs cv:text-foreground" data-part="ease-editor">
    <EaseCurve :value="cur" :handles @drag="onDrag" />
    <div class="cv:flex cv:min-w-[212px] cv:flex-1 cv:flex-col cv:gap-1.5">
      <ToggleGroupRoot v-if="parametric" v-model="tab" type="single" :aria-label="$t('easing.mode')" class="cv:flex cv:self-start cv:rounded-sm cv:bg-accent/40 cv:p-0.5">
        <ToggleGroupItem v-for="m in EASE_MODES" :key="m" :value="m" :class="btn">
          {{ $t(`easing.${m}`) }}
        </ToggleGroupItem>
      </ToggleGroupRoot>
      <EasePresets v-if="mode === 'preset'" :value="cur" :allowed="presets" @pick="set($event, false)" />
      <template v-else-if="mode === 'bezier'">
        <input
          :value="bezierDraft ?? bezierText"
          spellcheck="false"
          :aria-label="$t('easing.bezierLabel')"
          :aria-invalid="bezierBad"
          :class="[field, 'cv:w-[170px]', bezierBad && 'cv:border-destructive']"
          data-part="ease-bezier"
          @input="bezierDraft = ($event.target as HTMLInputElement).value"
          @keydown.enter="commitBezier"
          @blur="commitBezier"
        >
        <div class="cv:text-muted-foreground">{{ $t('easing.bezierHint') }}</div>
      </template>
      <div v-else-if="mode === 'steps'" class="cv:flex cv:flex-wrap cv:items-center cv:gap-1.5">
        <ScrubNumber
          :model-value="steps.n"
          label="n"
          :min="1"
          :max="200"
          :accepts="{ max: undefined }"
          :step="1"
          :precision="0"
          :title="$t('easing.stepsCount')"
          class="cv:w-[92px]"
          @update:model-value="set(stepsText($event, steps.start), true)"
          @commit="set(stepsText($event, steps.start), false)"
        />
        <select
          :value="steps.start ? 'start' : 'end'"
          :aria-label="$t('easing.jump')"
          :class="field"
          data-part="ease-jump"
          @change="set(stepsText(steps.n, ($event.target as HTMLSelectElement).value === 'start'), false)"
        >
          <option value="end">{{ $t('easing.jumpEnd') }}</option>
          <option value="start">{{ $t('easing.jumpStart') }}</option>
        </select>
      </div>
      <template v-else>
        <div class="cv:flex cv:flex-wrap cv:items-center cv:gap-1.5">
          <ScrubNumber
            v-for="f in SPRING_FIELDS"
            :key="f.key"
            :model-value="spring[f.key]"
            :label="f.key"
            :min="f.min"
            :max="f.max"
            :accepts="{ min: f.least, max: undefined }"
            :step="f.step"
            :title="$t(`easing.spring_${f.key}`)"
            class="cv:w-[92px]"
            @update:model-value="setSpring(f.key, $event, true)"
            @commit="setSpring(f.key, $event, false)"
          />
        </div>
        <div class="cv:text-muted-foreground">{{ $t('easing.springHint') }}</div>
      </template>
      <span class="cv:font-mono cv:text-xs cv:text-muted-foreground" data-part="ease-name">{{ name }}</span>
      <slot />
    </div>
  </div>
</template>
