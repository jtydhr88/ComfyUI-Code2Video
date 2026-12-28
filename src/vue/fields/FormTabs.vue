<script setup lang="ts">
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'
import { ref } from 'vue'

import { tab as tabClass } from '../common/ui'
import { useWidgetHost } from '../widgetHost'

const { text, part } = defineProps<{ text: string; part: string }>()
const emit = defineEmits<{ type: [text: string]; done: [] }>()
const host = useWidgetHost()
const tab = ref('form')
</script>

<template>
  <TabsRoot
    v-model="tab"
    class="cv:flex cv:w-full cv:flex-1 cv:flex-col cv:rounded-md cv:border-[length:var(--node-widget-border-width,0)] cv:border-node-border cv:bg-input cv:text-xs cv:text-foreground cv:focus-within:ring-1 cv:focus-within:ring-ring"
    :data-part="part"
    @pointerdown.stop
    @keydown.stop
  >
    <TabsList class="cv:flex cv:h-7 cv:shrink-0 cv:items-center cv:gap-0.5 cv:pr-1 cv:pl-3" :aria-label="$t('params.views')">
      <span class="cv:min-w-0 cv:truncate cv:text-2xs cv:text-node-foreground cv:select-none">{{ host.label.value }}</span>
      <span class="cv:flex-1" />
      <slot name="tools" />
      <TabsTrigger value="form" :class="tabClass"><slot name="form">{{ $t('params.form') }}</slot></TabsTrigger>
      <TabsTrigger value="json" :class="tabClass"><slot name="raw">{{ $t('params.json') }}</slot></TabsTrigger>
    </TabsList>
    <TabsContent value="form" class="cv:flex cv:flex-col cv:gap-1.5 cv:px-3 cv:pt-1 cv:pb-3 cv:outline-none">
      <slot />
    </TabsContent>
    <TabsContent value="json" class="cv:flex cv:min-h-0 cv:flex-1 cv:px-1.5 cv:pb-1.5 cv:outline-none">
      <textarea
        :value="text"
        :readonly="host.linked.value"
        spellcheck="false"
        :aria-label="host.inputName"
        class="cv:min-h-28 cv:w-full cv:flex-1 cv:resize-none cv:rounded-sm cv:border-0 cv:bg-transparent cv:p-1.5 cv:font-mono cv:text-xs cv:text-foreground cv:outline-none"
        data-part="raw"
        @input="emit('type', ($event.target as HTMLTextAreaElement).value)"
        @change="emit('done')"
      />
    </TabsContent>
  </TabsRoot>
</template>
