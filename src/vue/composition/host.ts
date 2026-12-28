import { inject, type InjectionKey } from 'vue'

import type { PreviewClient } from '../../core/previewClient'
import type { ApiPrompt, EditBatch, Told } from '../../core/types'

export interface CompositionView { schedule: () => void; refresh: (force: boolean) => void; pick: (from: [number, number]) => Promise<[number, number] | null> }

export interface CompositionHost {
  client: PreviewClient
  nodeId: () => string
  getPrompt: () => Promise<ApiPrompt | null>
  apply: (batch: EditBatch) => void
  undo: () => void
  redo: () => void
  selectNode: (id: string) => void
  mark: (told: Omit<Told, 'title'>[]) => void
  nameOf: (id: string) => { title?: string; part: string }
  register: (view: CompositionView) => () => void
}

export const COMPOSITION_HOST: InjectionKey<CompositionHost> = Symbol('c2v-composition-host')

export function useCompositionHost (): CompositionHost {
  const host = inject(COMPOSITION_HOST)
  if (!host) throw new Error('useCompositionHost outside a Composition widget')
  return host
}
