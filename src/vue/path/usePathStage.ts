import { useDebounceFn } from '@vueuse/core'
import { computed, onMounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PreviewInfo } from '../../core/types'
import type { WidgetHost } from '../widgetHost'
import type { PathStageInfo } from './types'

export type PathSpace = 'canvas' | 'shape' | 'mask'

const num = (v: unknown, d: number) => (typeof v === 'number' && Number.isFinite(v) ? v : d)

export function usePathStage (host: WidgetHost, space: PathSpace, motion: boolean) {
  const { t } = useI18n()
  const info = shallowRef<PreviewInfo | null>(null)
  const error = ref<string | null>(null)
  const loaded = ref(false)
  const width = host.sibling<number>('width')
  const height = host.sibling<number>('height')
  const easing = host.sibling<string>('easing')
  const offset = host.sibling<number>('offset')
  const loop = host.sibling<boolean>('loop')
  const progressLinked = host.inputLinked('progress')

  async function load () {
    try {
      info.value = await host.describe()
      error.value = null
    } catch (e) {
      error.value = (e as Error).message
    }
    loaded.value = true
  }

  const refresh = useDebounceFn(load, 150)
  onMounted(load)

  const stage = computed<PathStageInfo>(() => {
    const i = info.value
    const W = i?.width || 1920, H = i?.height || 1080
    if (space !== 'canvas') {
      const w = num(width.value, 0.2) * (space === 'shape' ? W : 1)
      const h = num(height.value, 0.2) * (space === 'shape' ? H : 1)
      return { width: w > 0 && h > 0 ? 1000 * w / h : 1000, height: 1000, note: t('pathEditor.boxSpace') }
    }
    const layer = i?.layers.find((l) => l.chain.some((c) => c.kind === 'motionPath' && c.node === host.nodeId()))
    const note = error.value
      ? t('pathEditor.previewError', { message: error.value })
      : loaded.value && !i ? t('pathEditor.noComposition') : motion && progressLinked.value ? t('pathEditor.progressLinked') : undefined
    return {
      width: W,
      height: H,
      duration: i?.id ? i.duration : 0,
      frameUrl: i?.id ? (time: number) => host.frameUrl(i.id!, time) : null,
      motion: motion && layer && !progressLinked.value
        ? { start: layer.start, duration: layer.end - layer.start, easing: easing.value ?? 'linear', offset: num(offset.value, 0), loop: !!loop.value }
        : null,
      note,
    }
  })

  return { stage, refresh }
}
