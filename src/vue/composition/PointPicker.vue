<script setup lang="ts">
import { onMounted, ref, useTemplateRef } from 'vue'

import { localPoint } from '../common/pointer'

const { place } = defineProps<{ place: [number, number] }>()
const emit = defineEmits<{ pick: [x: number, y: number]; cancel: [] }>()
const layer = useTemplateRef<HTMLDivElement>('layer')
const at = ref(place)

onMounted(() => layer.value?.focus({ preventScroll: true }))

function down (e: PointerEvent) {
  if (e.button === 0) emit('pick', ...localPoint(layer.value!, e))
}
</script>

<template>
  <div
    ref="layer"
    tabindex="0"
    class="cv:absolute cv:inset-0 cv:cursor-crosshair cv:outline-none cv:ring-2 cv:ring-primary cv:ring-inset"
    :aria-label="$t('composition.pickHint')"
    data-part="point-picker"
    @pointerdown.stop.prevent="down"
    @pointermove="at = localPoint(layer!, $event)"
    @keydown.esc.stop.prevent="emit('cancel')"
    @blur="emit('cancel')"
  >
    <span class="cv:pointer-events-none cv:absolute cv:inset-x-0 cv:h-px cv:bg-primary" :style="{ top: `${at[1]}px` }" />
    <span class="cv:pointer-events-none cv:absolute cv:inset-y-0 cv:w-px cv:bg-primary" :style="{ left: `${at[0]}px` }" />
    <span class="cv:pointer-events-none cv:absolute cv:bottom-2 cv:left-1/2 cv:-translate-x-1/2 cv:rounded-full cv:bg-popover/90 cv:px-3 cv:py-1 cv:text-xs cv:whitespace-nowrap cv:text-foreground">{{ $t('composition.pickHint') }}</span>
  </div>
</template>
