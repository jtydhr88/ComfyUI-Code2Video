<script setup lang="ts">
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'
import { computed, ref, useTemplateRef, watch } from 'vue'

import { comboEasing } from '../../core/easeEdit'
import { tab as tabClass } from '../common/ui'
import { useWidgetHost } from '../widgetHost'
import KeyGraph from './KeyGraph.vue'
import KeyTable from './KeyTable.vue'
import { useKeyDoc } from './useKeyDoc'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const easing = host.sibling<string>('easing')
const timeUnit = host.sibling<string>('time_unit')
const beats = computed(() => timeUnit.value === 'beats')
const tab = ref('table')
const graph = useTemplateRef<InstanceType<typeof KeyGraph>>('graph')

const text = computed(() => String(modelValue.value ?? ''))
const defaultEasing = computed(() => comboEasing(String(easing.value ?? ''), ''))

const kd = useKeyDoc(text, defaultEasing, (t, transient) => {
  modelValue.value = t
  if (transient) host.preview()
  else host.commit()
})

watch(tab, (t) => { if (t === 'graph') void graph.value?.frameAll() })

</script>

<template>
  <TabsRoot
    v-model="tab"
    class="cv:flex cv:h-[300px] cv:w-full cv:flex-col cv:overflow-hidden cv:rounded-md cv:border-[length:var(--node-widget-border-width,0)] cv:border-node-border cv:bg-input cv:text-xs cv:text-foreground cv:focus-within:ring-1 cv:focus-within:ring-ring"
    data-part="widget-c2v-keyframes"
    @pointerdown.stop
    @keydown.stop
  >
    <TabsList class="cv:flex cv:h-6 cv:shrink-0 cv:items-center cv:gap-0.5 cv:pr-1 cv:pl-3" :aria-label="$t('keys.views')">
      <span class="cv:min-w-0 cv:truncate cv:text-2xs cv:text-node-foreground cv:select-none">{{ host.label.value }}</span>
      <span class="cv:flex-1" />
      <TabsTrigger value="table" :class="tabClass">{{ $t('keys.table') }}</TabsTrigger>
      <TabsTrigger value="graph" :class="tabClass">{{ $t('keys.graph') }}</TabsTrigger>
    </TabsList>
    <TabsContent value="table" class="cv:flex cv:min-h-0 cv:flex-1 cv:flex-col cv:outline-none">
      <KeyTable :kd :beats :disabled="host.linked.value" />
    </TabsContent>
    <TabsContent value="graph" :force-mount="true" class="cv:min-h-0 cv:flex-1 cv:flex-col cv:outline-none cv:data-[state=active]:flex cv:data-[state=inactive]:hidden">
      <KeyGraph ref="graph" :kd :beats :disabled="host.linked.value" />
    </TabsContent>
  </TabsRoot>
</template>
