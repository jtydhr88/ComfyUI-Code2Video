import { until } from '@vueuse/core'
import { shallowReactive } from 'vue'

import type { CompositionView } from '../vue/composition/host'
import { app, type ComfyNode } from './app'
import { downstreamOf } from './graph'

export const viewOf = shallowReactive(new Map<ComfyNode, CompositionView>())

function inSight (node: ComfyNode): boolean {
  const [x, y, w, h] = app.canvas.ds.visible_area
  return node.pos[0] >= x && node.pos[1] >= y && node.pos[0] + node.size[0] <= x + w && node.pos[1] + node.size[1] / 2 <= y + h
}

export async function pickInPreview (node: ComfyNode, from: [number, number], warn: (key: string) => void): Promise<[number, number] | null> {
  const comp = downstreamOf(node, 'C2V_Composition')
  if (!comp) return warn('vector.noComposition'), null
  const { canvas } = app
  const back = { graph: canvas.graph, scale: canvas.ds.scale, offset: [canvas.ds.offset[0], canvas.ds.offset[1]] as [number, number] }
  const away = canvas.graph !== comp.graph || !inSight(comp)
  if (canvas.graph !== comp.graph) canvas.setGraph(comp.graph!)
  if (away) canvas.centerOnNode(comp)
  canvas.setDirty(true, true)
  await until(() => viewOf.has(comp)).toBe(true, { timeout: 4000 })
  const at = await viewOf.get(comp)?.pick(from) ?? null
  if (away) {
    if (canvas.graph !== back.graph) canvas.setGraph(back.graph!)
    canvas.ds.scale = back.scale
    canvas.ds.offset[0] = back.offset[0]
    canvas.ds.offset[1] = back.offset[1]
    canvas.setDirty(true, true)
  }
  return at
}
