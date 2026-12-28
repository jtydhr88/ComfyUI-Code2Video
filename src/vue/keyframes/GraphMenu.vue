<script setup lang="ts">
import { PopoverAnchor, PopoverContent, PopoverPortal, PopoverRoot } from 'reka-ui'
import { computed, ref } from 'vue'

import type { Easing } from '../../core/easing'
import EaseEditor from '../easing/EaseEditor.vue'
import type { KeyDocState } from './useKeyDoc'

const { kd, at, disabled = false } = defineProps<{ kd: KeyDocState; at: { x: number; y: number }; disabled?: boolean }>()
const emit = defineEmits<{ close: []; frame: [] }>()

const more = ref(false)
const anchor = computed(() => ({ getBoundingClientRect: () => DOMRect.fromRect({ x: at.x, y: at.y, width: 0, height: 0 }) }))
const segs = computed(() => [...kd.selected.value].filter((i) => i < kd.keys.value.length - 1))
const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
const common = computed<Easing | null>(() => (segs.value.length ? kd.keys.value[segs.value[0]].easing ?? null : null))

const ITEMS: { label: string; easing: Easing | undefined }[] = [
  { label: 'keys.menuDefault', easing: undefined },
  { label: 'keys.menuLinear', easing: 'linear' },
  { label: 'keys.menuHold', easing: 'hold' },
  { label: 'keys.menuEaseIn', easing: 'easeIn' },
  { label: 'keys.menuEaseOut', easing: 'easeOut' },
  { label: 'keys.menuEaseInOut', easing: 'easeInOut' },
]

function setEase (e: Easing | undefined, transient = false) {
  for (const i of segs.value) {
    const k = kd.keys.value[i]
    if (e === undefined) delete k.easing
    else k.easing = e
  }
  kd.commit(transient)
}

function pick (e: Easing | undefined) {
  setEase(e)
  emit('close')
}

function del () {
  kd.remove([...kd.selected.value])
  emit('close')
}

const item = 'cv:flex cv:h-6 cv:w-full cv:cursor-pointer cv:items-center cv:gap-2 cv:rounded-sm cv:px-2 cv:text-left cv:text-xs cv:text-foreground cv:hover:bg-accent cv:focus-visible:bg-accent cv:focus-visible:outline-none cv:disabled:cursor-default cv:disabled:opacity-40'
</script>

<template>
  <PopoverRoot :open="true" @update:open="(o) => !o && emit('close')">
    <PopoverAnchor :reference="anchor" />
    <PopoverPortal>
      <PopoverContent
        side="bottom"
        align="start"
        :side-offset="2"
        :class="['cv:z-[10000] cv:rounded-lg cv:border cv:border-node-border cv:bg-popover cv:p-1 cv:shadow-lg', !more && 'cv:w-56']"
        role="menu"
        @keydown="($event as KeyboardEvent).key !== 'Escape' && $event.stopPropagation()"
        @pointerdown.stop
        @wheel.stop
      >
        <EaseEditor v-if="more" :value="common" :default-label="$t('keys.default')" @change="(e, tr) => setEase(e, tr)" />
        <template v-else>
          <div class="cv:px-2 cv:py-1 cv:text-xs cv:text-muted-foreground">{{ $t('keys.menuTitle') }}</div>
          <button
            v-for="it in ITEMS"
            :key="it.label"
            type="button"
            role="menuitemradio"
            :aria-checked="segs.length > 0 && segs.every((i) => same(kd.keys.value[i].easing, it.easing))"
            :disabled="disabled || !segs.length"
            :class="item"
            @click="pick(it.easing)"
          >
            <span class="cv:w-3 cv:text-primary">{{ segs.length > 0 && segs.every((i) => same(kd.keys.value[i].easing, it.easing)) ? '✓' : '' }}</span>
            {{ $t(it.label) }}
          </button>
          <button type="button" role="menuitem" :disabled="disabled || !segs.length" :class="item" data-part="graph-menu-more" @click="more = true">
            <span class="cv:w-3" />{{ $t('keys.menuMore') }}
          </button>
          <div class="cv:my-1 cv:h-px cv:bg-node-border" />
          <button
            type="button"
            role="menuitem"
            :disabled="disabled || !kd.selected.value.size || kd.keys.value.length - kd.selected.value.size < 1"
            :class="item"
            @click="del"
          >
            <span class="cv:w-3" />{{ $t('keys.menuDelete') }}
          </button>
          <button type="button" role="menuitem" :class="item" @click="emit('frame'); emit('close')">
            <span class="cv:w-3" />{{ $t('keys.menuFrame') }}
          </button>
        </template>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
