<script setup lang="ts">
import { TooltipArrow, TooltipContent, TooltipPortal, TooltipProvider, TooltipRoot, TooltipTrigger } from 'reka-ui'

const { text, side = 'top' } = defineProps<{ text: string; side?: 'top' | 'bottom' | 'left' | 'right' }>()
</script>

<template>
  <TooltipProvider :delay-duration="400">
    <TooltipRoot :disabled="!text">
      <TooltipTrigger as-child>
        <slot />
      </TooltipTrigger>
      <TooltipPortal>
        <TooltipContent
          :side
          :side-offset="4"
          :collision-padding="8"
          class="cv:pointer-events-none cv:z-[10000] cv:max-w-96 cv:rounded-md cv:border cv:border-border cv:bg-background cv:px-3 cv:py-2 cv:text-xs/tight cv:whitespace-pre-line cv:text-foreground cv:shadow-md"
        >
          {{ text }}
          <TooltipArrow :width="10" :height="5" class="cv:-mt-px cv:fill-background cv:stroke-border" />
        </TooltipContent>
      </TooltipPortal>
    </TooltipRoot>
  </TooltipProvider>
</template>
