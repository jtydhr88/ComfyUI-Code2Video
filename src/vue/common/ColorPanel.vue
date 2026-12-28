<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { colorToHsva, type HSVA, hsvaToText, opaqueHex } from '../../core/color'
import { parseColor } from '../../core/values'
import ColorSlider from './ColorSlider.vue'
import SaturationValue from './SaturationValue.vue'

const { alpha = true } = defineProps<{ alpha?: boolean }>()
const modelValue = defineModel<string>({ required: true })
const emit = defineEmits<{ commit: [value: string] }>()

const hsva = ref<HSVA>(colorToHsva(modelValue.value))
const hexDraft = ref<string | null>(null)
const alphaDraft = ref<string | null>(null)
const bad = ref(false)

watch(modelValue, (v) => {
  if (v !== hsvaToText(hsva.value)) hsva.value = colorToHsva(v, hsva.value)
})

const hex = computed(() => opaqueHex(hsva.value))
const percent = computed(() => Math.round(hsva.value.a * 100))

function update (next: Partial<HSVA>, final: boolean) {
  hsva.value = { ...hsva.value, ...next }
  const text = hsvaToText(hsva.value)
  modelValue.value = text
  if (final) emit('commit', text)
}

function commitHex () {
  if (hexDraft.value === null) return
  const raw = hexDraft.value.trim()
  const t = /^[0-9a-f]{3,8}$/i.test(raw) ? `#${raw}` : raw
  hexDraft.value = null
  const c = parseColor(t)
  bad.value = !c
  if (!c) return
  hsva.value = { ...colorToHsva(t, hsva.value), a: c[3] < 1 ? c[3] : hsva.value.a }
  update({}, true)
}

function commitAlpha () {
  if (alphaDraft.value === null) return
  const v = Number(alphaDraft.value)
  alphaDraft.value = null
  if (Number.isFinite(v)) update({ a: Math.min(100, Math.max(0, v)) / 100 }, true)
}
</script>

<template>
  <div class="cv:flex cv:w-[211px] cv:flex-col cv:gap-2" data-part="color-panel">
    <SaturationValue
      :hue="hsva.h"
      :saturation="hsva.s"
      :value="hsva.v"
      :aria-label="$t('color.saturationValue')"
      @update="(s, v, final) => update({ s, v }, final)"
    />
    <ColorSlider type="hue" :model-value="hsva.h" :max="360" :aria-label="$t('color.hue')" @update="(h, final) => update({ h }, final)" />
    <ColorSlider
      v-if="alpha"
      type="alpha"
      :model-value="hsva.a * 100"
      :max="100"
      :color="hex"
      :aria-label="$t('color.alpha')"
      @update="(a, final) => update({ a: a / 100 }, final)"
    />
    <div class="cv:flex cv:h-6 cv:items-center cv:gap-1 cv:rounded-sm cv:bg-input cv:px-1.5 cv:text-xs cv:text-muted-foreground">
      <span>{{ $t('color.hex') }}</span>
      <input
        :value="hexDraft ?? hex"
        spellcheck="false"
        :aria-label="$t('color.hex')"
        :aria-invalid="bad"
        :class="['cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-center cv:font-mono cv:text-foreground cv:outline-none', bad && 'cv:text-destructive']"
        data-part="color-hex"
        @input="hexDraft = ($event.target as HTMLInputElement).value"
        @keydown.enter="commitHex"
        @blur="commitHex"
      >
      <template v-if="alpha">
        <span class="cv:h-3 cv:w-px cv:bg-border" />
        <input
          :value="alphaDraft ?? percent"
          type="number"
          min="0"
          max="100"
          :aria-label="$t('color.alpha')"
          class="cv:w-8 cv:min-w-0 cv:appearance-none cv:border-0 cv:bg-transparent cv:p-0 cv:text-right cv:font-mono cv:text-foreground cv:outline-none cv:[&::-webkit-inner-spin-button]:appearance-none"
          data-part="color-alpha"
          @input="alphaDraft = ($event.target as HTMLInputElement).value"
          @keydown.enter="commitAlpha"
          @blur="commitAlpha"
        >
        <span>%</span>
      </template>
    </div>
  </div>
</template>
