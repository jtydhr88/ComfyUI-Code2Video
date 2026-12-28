import { useDebounceFn } from '@vueuse/core'
import { ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PreviewError } from '../../core/previewClient'
import { applyEditsToPrompt, applyReorderToPrompt, buildModel, reorderSlot, type TimelineModel } from '../../core/timeline'
import type { ApiPrompt, EditBatch, PreviewInfo } from '../../core/types'
import type { CompositionHost } from './host'

const QUIET = ['nothing_yet', 'needs_run']

export function useSession (host: CompositionHost) {
  const { t } = useI18n()
  const prompt = shallowRef<ApiPrompt | null>(null)
  const info = shallowRef<PreviewInfo | null>(null)
  const model = shallowRef<TimelineModel | null>(null)
  const committed = shallowRef<PreviewInfo | null>(null)
  const error = shallowRef<unknown>(null)
  const busy = ref(false)
  let seq = 0
  let shown = 0
  let lastKey = ''

  async function describe (p: ApiPrompt, transient: boolean) {
    const n = ++seq
    busy.value = true
    try {
      const i = await host.client.describe(p, host.nodeId())
      if (n < shown) return
      shown = n
      error.value = null
      info.value = i
      host.mark(i.told ?? [])
      if (transient) return
      committed.value = i
      model.value = buildModel(i, { scene: (k) => t('composition.scene', { n: k }), audio: (k) => t('composition.audioTrack', { n: k }), node: host.nameOf, empty: t('composition.emptyLayer') })
    } catch (e) {
      if (n < shown) return
      shown = n
      error.value = e
      const { code, data = {} } = e as PreviewError
      host.mark(typeof data.node === 'string' && !QUIET.includes(code) ? [{ level: 'error', node: data.node, input: '', text: (e as Error).message }] : [])
    } finally {
      if (n === seq) busy.value = false
    }
  }

  async function refresh (force = false) {
    const p = await host.getPrompt()
    if (!p || !(host.nodeId() in p)) return
    const key = JSON.stringify([p, host.nodeId()])
    if (!force && key === lastKey && info.value) return
    lastKey = key
    prompt.value = p
    await describe(p, false)
  }

  const schedule = useDebounceFn(() => refresh(), 60)

  let pending: EditBatch | null = null
  let previewing = false

  async function runPreview () {
    previewing = true
    while (pending && prompt.value) {
      const b = pending
      pending = null
      const copy = JSON.parse(JSON.stringify(prompt.value)) as ApiPrompt
      applyEditsToPrompt(copy, b)
      if (b.reorder) {
        const r = b.reorder
        const keys = Object.keys(copy[r.node]?.inputs ?? {}).filter((k) => k.startsWith(r.group + '.') && copy[r.node].inputs[k] != null)
          .sort((a, c) => +a.replace(/\D+/g, '') - +c.replace(/\D+/g, ''))
        applyReorderToPrompt(copy, { node: r.node, group: r.group, keys }, r.order)
      }
      await describe(copy, true)
    }
    previewing = false
  }

  function preview (batch: EditBatch) {
    if (!prompt.value) return
    pending = batch
    if (!previewing) void runPreview()
  }

  async function commit (batch: EditBatch) {
    pending = null
    host.apply(batch)
    await refresh(true)
  }

  function reorderTarget (parent: string | null) {
    return model.value ? reorderSlot(prompt.value, model.value, parent) : null
  }

  function reorder (parent: string | null, order: number[], label: string) {
    const slot = reorderTarget(parent)
    if (slot) void commit({ label, inputs: [], reorder: { node: slot.node, group: slot.group, order } })
  }

  return { prompt, info, committed, model, error, busy, refresh, schedule, preview, commit, reorderTarget, reorder }
}
