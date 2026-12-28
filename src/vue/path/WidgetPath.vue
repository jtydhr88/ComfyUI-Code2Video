<script setup lang="ts">
import { computed } from 'vue'

import type { PathValue } from '../../core/pathEdit'
import { useWidgetHost } from '../widgetHost'
import PathEditor from './PathEditor.vue'
import { type PathSpace, usePathStage } from './usePathStage'

const modelValue = defineModel<string>({ default: '' })

const host = useWidgetHost()
const space = (host.spec.pathSpace as PathSpace | undefined) ?? 'canvas'
const pointsName = typeof host.spec.pathPoints === 'string' ? host.spec.pathPoints : null
const points = host.sibling<string>(pointsName ?? '')
const smooth = host.sibling<boolean>('smooth')
const closed = host.sibling<boolean>('closed')
const { stage, refresh } = usePathStage(host, space, !!pointsName)

const value = computed<PathValue>(() => ({
  path: modelValue.value ?? '',
  points: pointsName ? String(points.value ?? '') : '',
  smooth: smooth.value ?? true,
  closed: closed.value ?? false,
}))

function onChange (v: PathValue, transient: boolean) {
  modelValue.value = v.path
  if (pointsName) {
    points.value = v.points
    if (v.points) {
      smooth.value = v.smooth
      closed.value = v.closed
    }
  }
  if (transient) return
  host.commit()
  void refresh()
}
</script>

<template>
  <div
    class="cv:flex cv:min-h-0 cv:w-full cv:flex-1 cv:flex-col"
    data-part="widget-c2v-path"
  >
    <PathEditor
      :value
      :name="host.inputName"
      :points-mode="!!pointsName"
      :stage
      :disabled="host.linked.value"
      @change="onChange"
    />
  </div>
</template>
