<script setup lang="ts">
import { computed } from 'vue'

import type { Easing } from '../../core/easing'
import { curvePath } from '../../core/easeEdit'

const { value } = defineProps<{ value: Easing | null }>()
const d = computed(() => curvePath(value))
</script>

<template>
  <svg viewBox="0 -0.35 1 1.7" preserveAspectRatio="none" class="cv:shrink-0 cv:overflow-visible" aria-hidden="true">
    <path :d fill="none" stroke="currentColor" stroke-width="1.6" vector-effect="non-scaling-stroke" />
  </svg>
</template>
