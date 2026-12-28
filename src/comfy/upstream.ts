import type { ComfyGraph, ComfyNode } from './app'
import { levels, subgraphOf } from './graph'

export interface Origin { node: ComfyNode; slot: number }

function origin (graph: ComfyGraph, linkId: unknown): Origin | null {
  const link = linkId == null ? undefined : graph.getLink(linkId as Parameters<ComfyGraph['getLink']>[0])
  if (!link) return null
  if (String(link.origin_id) === '-10') {
    const host = levels().find((l) => l.graph === graph)?.hosts.at(-1)
    const name = host && subgraphOf(host)!.inputs[link.origin_slot]?.name
    return host && name ? originOf(host, name) : null
  }
  const node = graph.getNodeById(link.origin_id)
  const inner = node && subgraphOf(node)
  if (inner) return origin(inner, inner.outputs[link.origin_slot]?.linkIds[0])
  return node ? { node, slot: link.origin_slot } : null
}

export function originOf (node: ComfyNode, input: string): Origin | null {
  const slot = node.inputs?.find((i) => i.name === input)
  return slot && node.graph ? origin(node.graph, slot.link) : null
}

export function originType (node: ComfyNode, input: string): string | undefined {
  const from = originOf(node, input)
  return from ? String(from.node.outputs[from.slot]?.type) : undefined
}

const THROUGH = ['layer', 'target']

export function makerOf (node: ComfyNode, input: string): ComfyNode | null {
  let from = originOf(node, input)
  for (let steps = 0; from && steps < 200; steps++) {
    const { node: at } = from
    const through = at.comfyClass?.startsWith('C2V_') && THROUGH.find((n) => at.inputs?.some((i) => i.name === n))
    if (!through) return at
    from = originOf(at, through)
  }
  return null
}

export function* above (node: ComfyNode, inputs: string[] = node.inputs?.map((i) => i.name) ?? [], seen = new Set<ComfyNode>()): Generator<ComfyNode> {
  for (const name of inputs) {
    const from = originOf(node, name)
    if (!from || seen.has(from.node)) continue
    seen.add(from.node)
    yield from.node
    yield* above(from.node, undefined, seen)
  }
}

export const allNodes = (): ComfyNode[] => levels().flatMap((l) => [...l.graph.nodes])
