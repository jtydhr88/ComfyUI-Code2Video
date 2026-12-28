import { type App, shallowRef } from 'vue'

import { PreviewClient } from '../core/previewClient'
import { COMPOSITION_HOST, type CompositionView } from '../vue/composition/host'
import { api, type ComfyNode } from './app'
import { markFaults } from './faults'
import { viewOf } from './pickPoint'
import { declaredParams, graphHost, nameOf, placeOf, promptIdOf, selectNode } from './graph'

const views = new Set<CompositionView>()
export const previewClient = new PreviewClient(api)

export const declared = shallowRef<Record<string, unknown>>({})

export function refreshCompositions (force: boolean): void {
  declared.value = declaredParams()
  for (const v of views) {
    if (force) v.refresh(true)
    else v.schedule()
  }
}

export function installComposition (app: App, node: ComfyNode): void {
  const host = graphHost()
  queueMicrotask(() => {
    const [w, h] = node.size
    if (w < 640) node.setSize([640, h])
  })
  app.provide(COMPOSITION_HOST, {
    client: previewClient,
    nodeId: () => promptIdOf(node),
    getPrompt: async () => (placeOf(promptIdOf(node))?.node === node ? host.getPrompt() : null),
    apply: host.apply,
    undo: host.undo,
    redo: host.redo,
    selectNode,
    mark: (told) => markFaults(node, told),
    nameOf,
    register: (v) => {
      views.add(v)
      viewOf.set(node, v)
      return () => {
        views.delete(v)
        viewOf.delete(node)
      }
    },
  })
}
