<script setup lang="ts">
import type { Easing } from '../../core/easing'
import type { Key, KeyValue } from '../../core/keyframes'
import { ANY } from '../../core/scrub'
import ScrubNumber from '../common/ScrubNumber.vue'
import { iconBtn as icon, primaryBtn } from '../common/ui'
import KeyEaseButton from './KeyEaseButton.vue'
import KeyValueCell from './KeyValueCell.vue'
import type { KeyDocState } from './useKeyDoc'

const { kd, beats = false, disabled = false } = defineProps<{ kd: KeyDocState; beats?: boolean; disabled?: boolean }>()

const first = () => [...kd.selected.value][0] ?? null

function setTime (i: number, v: number, transient: boolean) {
  const keys = kd.keys.value
  const prev = keys[i - 1]?.t ?? -Infinity, next = keys[i + 1]?.t ?? Infinity
  keys[i].t = transient ? Math.min(next, Math.max(prev, v)) : v
  if (!transient) kd.sort()
  kd.commit(transient)
}

function setValue (k: Key, v: KeyValue, transient: boolean) {
  k.value = v
  kd.commit(transient)
}

function setEasing (k: Key, e: Easing | undefined, transient: boolean) {
  if (e === undefined) delete k.easing
  else k.easing = e
  kd.commit(transient)
}

function swap (a: number, b: number) {
  const keys = kd.keys.value
  const ka = keys[a], kb = keys[b]
  if (!ka || !kb) return
  ;[ka.value, kb.value] = [kb.value, ka.value]
  const ea = ka.easing, eb = kb.easing
  if (eb === undefined) delete ka.easing; else ka.easing = eb
  if (ea === undefined) delete kb.easing; else kb.easing = ea
  kd.selected.value = new Set([b])
  kd.commit(false)
}

function addKey () {
  const keys = kd.keys.value
  const i = first() ?? keys.length - 1
  const k = keys[i], next = keys[i + 1]
  const t = next ? (k.t + next.t) / 2 : k.t + 1
  kd.insert({ t: Math.round(t * 1000) / 1000, value: JSON.parse(JSON.stringify(k.value)) }, i + 1)
}

const grid = 'cv:grid cv:grid-cols-[18px_minmax(60px,78px)_minmax(90px,1fr)_minmax(84px,118px)_72px] cv:items-center cv:gap-1.5 cv:px-1.5'
</script>

<template>
  <div class="cv:flex cv:min-h-0 cv:flex-1 cv:flex-col cv:text-xs" data-part="key-table">
    <div :class="[grid, 'cv:border-b cv:border-node-border cv:pt-1 cv:pb-1.5 cv:tracking-wide cv:text-muted-foreground cv:uppercase']">
      <span>#</span><span>{{ $t(beats ? 'keys.timeBeats' : 'keys.time') }}</span><span>{{ $t('keys.value') }}</span><span>{{ $t('keys.easing') }}</span><span />
    </div>
    <div v-if="kd.error.value" class="cv:m-1.5 cv:rounded-md cv:border cv:border-destructive/60 cv:bg-destructive/10 cv:p-2 cv:text-foreground" role="alert" data-part="key-error">
      {{ $t('keys.error', { message: kd.error.value }) }}
    </div>
    <template v-else>
      <div class="cv:min-h-0 cv:flex-1 cv:overflow-x-hidden cv:overflow-y-auto cv:[scrollbar-width:thin]" data-capture-wheel="true">
        <div
          v-for="(k, i) in kd.keys.value"
          :key="i"
          :class="[grid, 'cv:rounded-sm cv:py-[3px] cv:hover:bg-accent/40', kd.selected.value.has(i) && 'cv:bg-primary/15']"
          :aria-selected="kd.selected.value.has(i)"
          data-part="key-row"
          @pointerdown="kd.select(i)"
        >
          <span class="cv:text-right cv:font-mono cv:text-muted-foreground">{{ i + 1 }}</span>
          <ScrubNumber
            :model-value="k.t"
            :step="0.01"
            :precision="3"
            :min="0"
            :accepts="ANY"
            :disabled
            :title="$t(beats ? 'keys.timeBeats' : 'keys.time')"
            @update:model-value="setTime(i, $event, true)"
            @commit="setTime(i, $event, false)"
          />
          <KeyValueCell :value="k.value" :disabled @change="(v, tr) => setValue(k, v, tr)" />
          <KeyEaseButton
            :easing="k.easing"
            :default-easing="kd.defaultEasing.value"
            :last="i === kd.keys.value.length - 1"
            :disabled
            @change="(e, tr) => setEasing(k, e, tr)"
          />
          <div class="cv:flex cv:justify-end">
            <button type="button" :class="icon" :disabled="disabled || i === 0" :aria-label="$t('keys.swapUp')" :title="$t('keys.swapUp')" @click="swap(i, i - 1)">↑</button>
            <button type="button" :class="icon" :disabled="disabled || i === kd.keys.value.length - 1" :aria-label="$t('keys.swapDown')" :title="$t('keys.swapDown')" @click="swap(i, i + 1)">↓</button>
            <button type="button" :class="icon" :disabled="disabled || kd.keys.value.length <= 1" :aria-label="$t('keys.delete')" :title="$t('keys.delete')" @click="kd.remove([i])">✕</button>
          </div>
        </div>
      </div>
      <div class="cv:flex cv:items-center cv:gap-1.5 cv:border-t cv:border-node-border cv:p-1.5">
        <button
          type="button"
          :disabled
          :class="primaryBtn"
          :title="$t('keys.addTitle')"
          data-part="key-add"
          @click="addKey"
        >
          + {{ $t('keys.add') }}
        </button>
      </div>
    </template>
  </div>
</template>
