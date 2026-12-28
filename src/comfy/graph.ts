import { byNumber, lastOf, partNames, scopeOf } from '../core/filmIds'
import { parseParams } from '../core/paramsDoc'
import type { ApiPrompt, EditBatch } from '../core/types'
import { app, checkState, type ComfyGraph, type ComfyNode, type NodeId, type Subgraph, tracker, type Widget } from './app'

export interface EditHost {
  getPrompt: () => Promise<ApiPrompt | null>
  apply: (batch: EditBatch) => void
  undo: () => void
  redo: () => void
}

export function rootGraph (): ComfyGraph {
  return app.rootGraph
}

export function subgraphOf (node: ComfyNode): Subgraph | undefined {
  return node.isSubgraphNode() ? node.subgraph : undefined
}

export interface Place { node: ComfyNode; hosts: ComfyNode[] }
export interface Level { id: string; part: string; graph: ComfyGraph; hosts: ComfyNode[] }

export function levels (top: Level = { id: '', part: '', graph: rootGraph(), hosts: [] }): Level[] {
  const hosts = top.graph.nodes.filter((n) => n.isSubgraphNode()).sort((a, b) => byNumber(String(a.id), String(b.id)))
  const names = partNames(hosts.map((h) => h.title))
  return [top, ...hosts.flatMap((host, i) => levels({
    id: top.id ? `${top.id}:${host.id}` : String(host.id),
    part: top.part ? `${top.part}/${names[i]}` : names[i],
    graph: subgraphOf(host)!,
    hosts: [...top.hosts, host],
  }))]
}

export function placeOf (id: string): Place | null {
  const level = levels().find((l) => l.id === scopeOf(id))
  const node = level?.graph.getNodeById(lastOf(id) as NodeId)
  return node ? { node, hosts: level!.hosts } : null
}

export function nodeByPromptId (id: string): ComfyNode | null {
  return placeOf(id)?.node ?? null
}

export function promptIdOf (node: ComfyNode): string {
  const id = levels().find((l) => l.graph === node.graph)?.id
  return id ? `${id}:${node.id}` : String(node.id)
}

export function widgetOf (node: ComfyNode, name: string): Widget | undefined {
  return node.widgets?.find((w) => w.name === name)
}

export function declaredParams (): Record<string, unknown> {
  const texts = levels().flatMap((l) => l.graph.nodes.filter((n) => n.comfyClass === 'C2V_CompositionParams').map((n) => String(widgetOf(n, 'params')?.value ?? '')))
  return Object.fromEntries(texts.flatMap((text) => parseParams(text).params.map((p) => [p.name, p.default])).reverse())
}

export const typeTitle = (node: ComfyNode): string => node.constructor.title ?? ''
export const givenTitle = (node: ComfyNode): string | undefined => node.title !== typeTitle(node) ? node.title : undefined

export function nameOf (id: string): { title?: string; part: string } {
  const place = placeOf(id)
  if (!place) return { part: '' }
  const { node, hosts } = place
  return { title: givenTitle(node), part: hosts.map((h) => h.title).join('/') }
}

type Outlet = [graph: ComfyGraph, node: ComfyNode, slot: number]

function readers ([graph, node, slot]: Outlet, hosts: Map<ComfyGraph, ComfyNode[]>): Outlet[] {
  return (node.outputs[slot]?.links ?? []).flatMap((id) => {
    const link = graph.getLink(id)
    if (!link) return []
    if (String(link.target_id) === '-20') return (hosts.get(graph) ?? []).flatMap((h) => readers([h.graph!, h, link.target_slot], hosts))
    const target = graph.getNodeById(link.target_id)
    return target ? within(target, link.target_slot) : []
  })
}

function within (node: ComfyNode, slot: number): Outlet[] {
  const inner = subgraphOf(node)
  if (!inner) return (node.outputs ?? []).map((_, k): Outlet => [node.graph!, node, k])
  return (inner.inputs[slot]?.linkIds ?? []).flatMap((id) => {
    const link = inner.getLink(id)
    const target = link && inner.getNodeById(link.target_id)
    return target ? within(target, link.target_slot) : []
  })
}

export function downstreamOf (node: ComfyNode, comfyClass: string): ComfyNode | null {
  const hosts = new Map<ComfyGraph, ComfyNode[]>()
  for (const l of levels()) if (l.hosts.length) hosts.set(l.graph, [...hosts.get(l.graph) ?? [], l.hosts.at(-1)!])
  const seen = new Set<string>()
  const queue = (node.outputs ?? []).map((_, k): Outlet => [node.graph!, node, k])
  for (const at of queue) {
    for (const next of readers(at, hosts)) {
      if (next[1].comfyClass === comfyClass) return next[1]
      const key = `${promptIdOf(next[1])}#${next[2]}`
      if (!seen.has(key)) {
        seen.add(key)
        queue.push(next)
      }
    }
  }
  return null
}

export function writableWidget ({ node, hosts }: Place, input: string): { node: ComfyNode; widget: Widget } | null {
  const w = widgetOf(node, input)
  const slot = node.inputs?.findIndex((i) => i.name === input) ?? -1
  if (slot >= 0 && node.isInputConnected(slot)) {
    const link = node.graph!.getLink(node.inputs[slot].link)
    if (link && hosts.length && String(link.origin_id) === '-10') {
      const host = hosts.at(-1)!
      return writableWidget({ node: host, hosts: hosts.slice(0, -1) }, subgraphOf(host)!.inputs[link.origin_slot].name)
    }
    const src = link && node.graph!.getNodeById(link.origin_id)
    if (src && (src.type === 'PrimitiveNode' || src.comfyClass === 'PrimitiveNode')) {
      const pw = src.widgets?.[0]
      if (pw) return { node: src, widget: pw }
    }
    if (src && !w) return null
  }
  return w ? { node, widget: w } : null
}

export function setWidgetValue (node: ComfyNode, widget: Widget, value: unknown): void {
  widget.value = value as Widget['value']
  try { widget.callback?.(widget.value, app.canvas, node) } catch (e) { console.warn('[Code2Video] widget callback failed', e) }
  node.setDirtyCanvas(true, true)
}

export function applyInputs (batch: EditBatch, transient: boolean): string[] {
  const missing: string[] = []
  for (const e of batch.inputs) {
    const place = placeOf(e.node)
    const target = place && writableWidget(place, e.input)
    if (!target) { missing.push(`${e.node}.${e.input}`); continue }
    setWidgetValue(target.node, target.widget, e.value)
  }
  if (batch.reorder) reorderLinks(batch.reorder.node, batch.reorder.group, batch.reorder.order)
  rootGraph().setDirtyCanvas(true, true)
  if (!transient) checkState()
  return missing
}

export function reorderLinks (nodeId: string, group: string, order: number[]): boolean {
  const node = nodeByPromptId(nodeId)
  if (!node?.inputs) return false
  const slots = node.inputs.map((inp, i) => ({ inp, i })).filter(({ inp, i }) => inp.name.startsWith(group + '.') && node.isInputConnected(i))
    .sort((a, b) => +a.inp.name.replace(/\D+/g, '') - +b.inp.name.replace(/\D+/g, ''))
  if (slots.length !== order.length) return false
  const origins = slots.map(({ i }) => {
    const l = node.getInputLink(i)
    return l ? { node: node.graph!.getNodeById(l.origin_id), slot: l.origin_slot } : null
  })
  if (origins.some((o) => !o?.node)) return false
  order.forEach((src, i) => {
    if (src === i) return
    const o = origins[src]!
    o.node!.connect(o.slot, node, slots[i].i)
  })
  return true
}

export function graphHost (): EditHost {
  return {
    getPrompt: async () => {
      try {
        return (await app.graphToPrompt()).output as ApiPrompt
      } catch (e) {
        console.warn('[Code2Video] graphToPrompt failed', e)
        return null
      }
    },
    apply: (batch) => { applyInputs(batch, false) },
    undo: () => { void tracker()?.undo() },
    redo: () => { void tracker()?.redo() },
  }
}

export function selectNode (id: string): void {
  const place = placeOf(id)
  if (!place) return
  const n = place.node
  if (app.canvas.graph !== n.graph) app.canvas.setGraph(n.graph!)
  app.canvas.selectNode(n)
  app.canvas.centerOnNode(n)
  app.canvas.setDirty(true, true)
}
