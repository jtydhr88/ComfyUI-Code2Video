import { hiddenInputs, SHOWN } from '../nodes/shown'
import type { ComfyNode } from './app'
import { widgetOf } from './graph'
import { originType } from './upstream'

const linkedAt = (node: ComfyNode, name: string) => (node.inputs ?? []).some((x, i) => (x.name === name || x.name.startsWith(`${name}.`)) && node.isInputConnected(i))

export function hiddenOn (node: ComfyNode): Set<string> {
  if (!SHOWN[node.comfyClass ?? '']) return new Set()
  return hiddenInputs(node.comfyClass!, {
    value: (name) => widgetOf(node, name)?.value,
    linked: (name) => linkedAt(node, name),
    source: (name) => originType(node, name),
  })
}
