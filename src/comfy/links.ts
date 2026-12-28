import { socketName } from '../core/filmIds'
import type { ComfyNode, Subgraph } from './app'
import { bringInput } from './shownInputs'
import { type Level, levels, type Place, subgraphOf } from './graph'

function slotOf (node: ComfyNode, input: string): number {
  bringInput(node, input)
  const i = node.inputs?.findIndex((x) => x.name === input) ?? -1
  if (i < 0) throw new Error(`${node.title} has no input ${input}`)
  return i
}

export function unlink ({ node }: Place, input: string): void {
  node.disconnectInput(slotOf(node, input))
}

function lifted (from: Place, slot: number, depth: number, name: string): { node: ComfyNode; slot: number } {
  let node = from.node
  for (let i = from.hosts.length - 1; i >= depth; i--) {
    const host = from.hosts[i], graph = subgraphOf(host)!
    const there = graph.outputs.findIndex((o) => {
      const link = o.linkIds[0] === undefined ? undefined : graph.getLink(o.linkIds[0])
      return link && String(link.origin_id) === String(node.id) && link.origin_slot === slot
    })
    const out = node.outputs![slot]
    if (there < 0) graph.addOutput(freeName(graph.outputs, name), String(out.type)).connect(out, node)
    slot = there < 0 ? graph.outputs.length - 1 : there
    node = host
  }
  return { node, slot }
}

function freeName (taken: { name: string }[], name: string): string {
  let k = 1
  while (taken.some((x) => x.name === (k === 1 ? name : `${name}_${k}`))) k++
  return k === 1 ? name : `${name}_${k}`
}

interface Source { id: string; slot: number; name: string; type: string; connect: (target: ComfyNode, input: number) => unknown }

function output (node: ComfyNode, slot: number, name: string): Source {
  const { type } = node.outputs![slot]
  return { id: String(node.id), slot, name, type: String(type), connect: (target, input) => node.connect(slot, target, input) }
}

function entry (graph: Subgraph, slot: number): Source {
  const e = graph.inputs[slot]
  return { id: '-10', slot, name: e.name, type: e.type, connect: (target, input) => e.connect(target.inputs![input], target) }
}

function lowered (source: Source, host: ComfyNode): Source {
  const graph = subgraphOf(host)!
  let i = host.inputs!.findIndex((x) => {
    const l = x.link == null ? undefined : host.graph!.getLink(x.link)
    return l && String(l.origin_id) === source.id && l.origin_slot === source.slot
  })
  if (i < 0) {
    const name = freeName(graph.inputs, source.name)
    graph.addInput(name, source.type)
    i = slotOf(host, name)
    source.connect(host, i)
  }
  return entry(graph, graph.inputs.findIndex((x) => x.name === host.inputs![i].name))
}

export function link (from: Place, fromId: string, slot: number, to: Place, input: string): void {
  let depth = 0
  while (depth < from.hosts.length && depth < to.hosts.length && from.hosts[depth] === to.hosts[depth]) depth++
  const name = socketName(fromId, slot, from.node.outputs![slot].name)
  const top = lifted(from, slot, depth, name)
  const source = to.hosts.slice(depth).reduce(lowered, output(top.node, top.slot, name))
  if (!source.connect(to.node, slotOf(to.node, input))) throw new Error(`${to.node.title}.${input} does not take what ${fromId} gives`)
}

function idle ({ graph, hosts }: Level): { id: string; remove: () => void }[] {
  const host = hosts.at(-1)
  if (!host) return []
  const inner = graph as Subgraph
  return [
    ...inner.inputs.filter((s) => !s.linkIds.length).map((s) => ({ id: s.id, remove: () => inner.removeInput(s) })),
    ...inner.outputs.filter((s, i) => !s.linkIds.length || !host.outputs![i].links?.length).map((s) => ({ id: s.id, remove: () => inner.removeOutput(s) })),
  ]
}

export function idleSockets (): Set<string> {
  return new Set(levels().flatMap(idle).map((s) => s.id))
}

export function dropIdleSockets (kept: Set<string>): void {
  for (;;) {
    const s = levels().flatMap(idle).find((x) => !kept.has(x.id))
    if (!s) return
    s.remove()
  }
}
