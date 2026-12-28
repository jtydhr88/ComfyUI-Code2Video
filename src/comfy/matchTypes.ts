import type { ComfyNode } from './app'
import { rootGraph } from './graph'

export function settleMatchTypes (): void {
  const root = rootGraph()
  for (const graph of [root, ...root.subgraphs.values()]) {
    for (const node of graph.nodes) {
      if (!node.comfyClass?.startsWith('C2V_')) continue
      const names = matchedInputs(node)
      node.inputs?.forEach((input, slot) => {
        const link = names.has(input.name) && node.getInputLink(slot)
        if (link) node.onConnectionsChange?.(1, slot, true, link, input)
      })
    }
  }
}

function matchedInputs (node: ComfyNode): Set<string> {
  return new Set(Object.values(node.comfyDynamic?.matchType ?? {}).flatMap((group) => Object.keys(group)))
}
