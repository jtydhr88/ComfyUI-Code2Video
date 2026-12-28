<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useTemplateRef } from 'vue'

import type { Bar } from '../../core/timeline'
import { markersOf } from '../../core/timelineView'
import type { EditBatch } from '../../core/types'
import { useCompositionHost } from './host'
import PreviewPlayer from './PreviewPlayer.vue'
import SplitHandle from './SplitHandle.vue'
import TimelinePanel from './TimelinePanel.vue'
import { useMedia } from './useMedia'
import { useSession } from './useSession'

const host = useCompositionHost()
const session = useSession(host)
const media = useMedia(host.client, session.committed)
const playerRef = useTemplateRef<InstanceType<typeof PreviewPlayer>>('player')
const time = ref(0)
const solo = ref<string | null>(null)
const range = ref<[number, number] | null>(null)
const split = ref(52)
const markers = computed(() => markersOf(session.prompt.value))

function change (batch: EditBatch, transient: boolean) {
  if (transient) session.preview(batch)
  else void session.commit(batch)
}

function open (bar: Bar) {
  if (bar.layer.source?.node) host.selectNode(bar.layer.source.node)
}

let unregister = () => {}
onMounted(() => {
  unregister = host.register({ schedule: () => void session.schedule(), refresh: (force) => void session.refresh(force), pick: async (from) => playerRef.value?.pick(from) ?? null })
  void session.refresh(true)
})
onUnmounted(() => unregister())
</script>

<template>
  <div
    class="cv:flex cv:min-h-120 cv:flex-1 cv:w-full cv:flex-col cv:overflow-hidden cv:rounded-md cv:border-[length:var(--node-widget-border-width,0)] cv:border-node-border cv:bg-input cv:text-xs cv:text-node-foreground cv:select-none"
    data-part="widget-c2v-composition"
    @pointerdown.stop
  >
    <div class="cv:min-h-0 cv:shrink-0" :style="{ height: `${split}%` }">
      <PreviewPlayer
        ref="player"
        v-model:solo="solo"
        :client="host.client"
        :info="session.info.value"
        :error="session.error.value"
        :busy="session.busy.value"
        :range
        @time="time = $event"
        @go="host.selectNode"
      />
    </div>
    <SplitHandle v-model="split" :aria-label="$t('composition.split')" :title="$t('composition.split')" />
    <div class="cv:min-h-0 cv:flex-1">
      <TimelinePanel
        v-model:solo="solo"
        v-model:range="range"
        :model="session.model.value"
        :time
        :markers
        :mix="media.mix.value"
        :tracks="media.tracks.value"
        :thumbs="media.thumbs.value"
        :can-reorder="(p) => !!session.reorderTarget(p)"
        @seek="(t, tr) => playerRef?.seek(t, tr)"
        @change="change"
        @reorder="session.reorder"
        @open="open"
        @toggle-play="playerRef?.toggle()"
        @undo="host.undo"
        @redo="host.redo"
      />
    </div>
  </div>
</template>
