<script setup lang="ts">
import { computed } from 'vue'

const { name } = defineProps<{ name: string }>()
const icon = computed<{ fill?: string; line?: string }>(() => (ICONS as Record<string, { fill?: string; line?: string }>)[name] ?? {})
</script>

<script lang="ts">
const ICONS = {
  play: { fill: 'M5 3.5v9l8-4.5z' },
  pause: { fill: 'M4.5 3h2.6v10H4.5zM8.9 3h2.6v10H8.9z' },
  stepBack: { line: 'M11.5 4 6.5 8l5 4M4.5 4v8' },
  stepFwd: { line: 'm4.5 4 5 4-5 4M11.5 4v8' },
  toStart: { line: 'M12 4 7 8l5 4M7 4 2 8l5 4' },
  loop: { line: 'M3 7V6a2 2 0 0 1 2-2h7.5M10.5 2l2 2-2 2M13 9v1a2 2 0 0 1-2 2H3.5M5.5 14l-2-2 2-2' },
  fit: { line: 'M2.5 6V3.5a1 1 0 0 1 1-1H6M10 2.5h2.5a1 1 0 0 1 1 1V6M13.5 10v2.5a1 1 0 0 1-1 1H10M6 13.5H3.5a1 1 0 0 1-1-1V10' },
  zoomIn: { line: 'M11.5 7a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0zM14 14l-3.6-3.6M5 7h4M7 5v4' },
  zoomOut: { line: 'M11.5 7a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0zM14 14l-3.6-3.6M5 7h4' },
  volume: { fill: 'M2.5 6h2.5l3.5-3v10L5 10H2.5z', line: 'M11 5.5a3.5 3.5 0 0 1 0 5M12.8 3.8a6 6 0 0 1 0 8.4' },
  mute: { fill: 'M2.5 6h2.5l3.5-3v10L5 10H2.5z', line: 'm11 6 3.5 4M14.5 6 11 10' },
  magnet: { line: 'M3.5 2.5v5a4.5 4.5 0 0 0 9 0v-5M3.5 5h2.5M10 5h2.5M6 2.5v5a2 2 0 0 0 4 0v-5' },
  undo: { line: 'M5.5 3 2.5 6l3 3M2.5 6h7a4 4 0 0 1 0 8H6' },
  redo: { line: 'm10.5 3 3 3-3 3M13.5 6h-7a4 4 0 0 0 0 8H10' },
  lock: { line: 'M4.7 7h6.6a1.2 1.2 0 0 1 1.2 1.2v4.1a1.2 1.2 0 0 1-1.2 1.2H4.7a1.2 1.2 0 0 1-1.2-1.2V8.2A1.2 1.2 0 0 1 4.7 7zM5.5 7V5a2.5 2.5 0 0 1 5 0v2' },
  link: { line: 'M6.5 9.5 9.5 6.5M7 4.5l1-1a2.8 2.8 0 0 1 4 4l-1 1M9 11.5l-1 1a2.8 2.8 0 0 1-4-4l1-1' },
  solo: { line: 'M13.5 8a5.5 5.5 0 1 1-11 0 5.5 5.5 0 0 1 11 0z', fill: 'M10.4 8a2.4 2.4 0 1 1-4.8 0 2.4 2.4 0 0 1 4.8 0z' },
  upload: { line: 'M8 10.5V2.8M4.8 5.8 8 2.6l3.2 3.2M2.8 10.5v2a1 1 0 0 0 1 1h8.4a1 1 0 0 0 1-1v-2' },
  target: { line: 'M12.5 8a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0zM8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3' },
  chevron: { line: 'm6 4 4 4-4 4' },
  close: { line: 'm4 4 8 8M12 4l-8 8' },
  warn: { line: 'M8 2.5 14 13H2zM8 6.5v3M8 11.2v.3' },
  points: { line: 'M3 12.5 6.5 5l3.5 6L13 3.5', fill: 'M4.5 12.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM8 5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM11.5 11a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z' },
  bezier: { line: 'M2.5 13.5C3 7 7 4 13.5 3.5M9 3.5h5M2.5 13.5V9', fill: 'M15 3.5a1.3 1.3 0 1 1-2.6 0 1.3 1.3 0 0 1 2.6 0zM3.8 9a1.3 1.3 0 1 1-2.6 0 1.3 1.3 0 0 1 2.6 0z' },
  smooth: { line: 'M2 10.5c2-6 4.2-6 6 0s4 6 6 0' },
  closed: { line: 'M8 2.5 13.5 6.5 11.5 13h-7L2.5 6.5z' },
  anchor: { line: 'M2 8h12', fill: 'M10 8a2 2 0 1 1-4 0 2 2 0 0 1 4 0z' },
  trash: { line: 'M2.5 4.5h11M6 4.5V2.8h4v1.7M4 4.5l.7 9h6.6l.7-9' },
  paste: { line: 'M5.5 3H4a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V4a1 1 0 0 0-1-1h-1.5M6 2h4v2H6zM5.5 8.5h5M5.5 11h3.5' },
}
</script>

<template>
  <svg viewBox="0 0 16 16" class="cv:size-3.5 cv:shrink-0" aria-hidden="true">
    <path v-if="icon.fill" :d="icon.fill" fill="currentColor" />
    <path v-if="icon.line" :d="icon.line" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
</template>
