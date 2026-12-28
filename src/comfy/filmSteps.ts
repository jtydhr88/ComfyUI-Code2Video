import type { ExportedSubgraph, INodeInputSlot, INodeOutputSlot, ISerialisedNode } from '@comfyorg/comfyui-frontend-types'

import { canvasId, type Ids } from '../core/filmIds'
import { around, drawnSize, homeOf, NODE_TITLE, PAD, placeBlock, type Rect, TITLE } from '../core/placeBlock'
import { app, type ComfyGraph, type ComfyNode, type Subgraph, type Widget } from './app'
import { type Level, levels, type Place, placeOf, rootGraph, setWidgetValue, subgraphOf, typeTitle, writableWidget } from './graph'
import { dropIdleSockets, idleSockets, link, unlink } from './links'

type Box = { pos: [number, number]; size: [number, number] }
type NodeJson = Record<string, unknown> & Box & { type: string; properties: Record<string, unknown> }

export interface Block {
  part: string
  title: string
  near: string[]
  nodes: NodeJson[]
  moved: (Box & { id: string })[]
  parts: (Box & { id: string; name: string; pictures: number })[]
  groups: { title: string; bounding: [number, number, number, number]; color: string }[]
}

export interface Change {
  rename: [string, string][]
  remove: string[]
  unlink: [string, string][]
  set: [string, string, unknown][]
  title: [string, string][]
  links: [string, string, string, number][]
  open: [string, boolean, number][]
  blocks: Block[]
}

export const changesNodes = (m: Change): boolean => [m.rename, m.remove, m.unlink, m.set, m.title, m.links, m.blocks].some((x) => x.length)

const FILM_ID = 'c2v_id'
const HOST_WIDTH = 300
const HOST_FOOTER = 36

const rectOf = (n: Box): Rect => [n.pos[0], n.pos[1] - NODE_TITLE, n.size[0], n.size[1] + NODE_TITLE]
const boxOf = (n: ComfyNode): Box => ({ pos: [n.pos[0], n.pos[1]], size: drawnSize(n.id, [n.size[0], n.size[1]], n.graph === app.canvas.graph) })

export function filmIdOf (node: ComfyNode): string | undefined {
  const id = node.properties[FILM_ID]
  return id === undefined ? undefined : String(id)
}

export function setFilmId (node: { properties?: Record<string, unknown> }, id: string): void {
  node.properties = { ...node.properties, [FILM_ID]: id }
}

function levelOf (part: string): Level {
  const level = levels().find((l) => l.part === part)
  if (!level) throw new Error(`the page has no part ${part}`)
  return level
}

function emptyPart (id: string, name: string): ExportedSubgraph {
  const io = { bounding: [0, 0, 120, 60] as [number, number, number, number] }
  return {
    id, name, version: 1, revision: 0, config: {}, extra: {}, state: { lastGroupId: 0, lastNodeId: 0, lastLinkId: 0, lastRerouteId: 0 },
    inputNode: { id: -10, ...io }, outputNode: { id: -20, ...io }, inputs: [], outputs: [], widgets: [], nodes: [], links: [], groups: [],
  } as unknown as ExportedSubgraph
}

function addPart (graph: ComfyGraph, id: string, name: string, pos: [number, number]): ComfyNode {
  const node = window.LiteGraph!.createNode(rootGraph().createSubgraph(emptyPart(id, name)).id)!
  node.title = name
  node.pos = pos
  graph.add(node)
  return node
}

function addNode (graph: ComfyGraph, json: NodeJson, pos: [number, number]): ComfyNode {
  const node = window.LiteGraph!.createNode(json.type)
  if (!node) throw new Error(`ComfyUI has no node ${json.type}`)
  graph.add(node)
  node.configure({
    ...json as unknown as ISerialisedNode, id: node.id, pos,
    inputs: (json.inputs as INodeInputSlot[]).map((i) => ({ ...i, link: null })),
    outputs: (json.outputs as INodeOutputSlot[]).map((o) => ({ ...o, links: null })),
  })
  return node
}

function addGroup (graph: ComfyGraph, title: string, [x, y, w, h]: Rect, color: string): void {
  const group = new window.LiteGraph!.LGraphGroup(title)
  group.pos = [x, y]
  group.size = [w, h]
  group.color = color
  graph.add(group)
}

class Changing {
  readonly gone: Place[] = []
  readonly made: { host: ComfyNode; pictures: number }[] = []

  constructor (readonly ids: Ids) {}

  place (film: string): Place {
    const id = canvasId(film, this.ids)
    const place = id === undefined ? null : placeOf(id)
    if (!place) throw new Error(`the page has no node ${film}`)
    const all = levels()
    for (const host of place.hosts) {
      const twins = all.filter((l) => l.graph === subgraphOf(host)).map((l) => l.part)
      if (twins.length > 1) throw new Error(`the parts ${twins.join(' and ')} are one subgraph used twice, a change inside one would show in the other`)
    }
    return place
  }

  take (film: string): Place {
    const place = this.place(film)
    delete this.ids[canvasId(film, this.ids)!]
    this.gone.push(place)
    return place
  }

  add (block: Block): void {
    const { graph, id: scope, hosts } = levelOf(block.part)
    const nodes = [...block.nodes, ...block.moved.map((m): NodeJson => ({
      ...this.take(m.id).node.serialize() as unknown as NodeJson, pos: m.pos, size: m.size }))]
    const parts = block.parts.filter((p) => !levels().some((l) => l.part === (block.part ? `${block.part}/${p.name}` : p.name)))
    const boxes = [...nodes, ...parts].map(rectOf).concat(block.groups.map((g): Rect => g.bounding))
    if (!boxes.length) return
    const [x, y, w, h] = around(boxes)
    const groups = graph.groups.map((g): Rect => [g.pos[0], g.pos[1], g.size[0], g.size[1]])
    const near = block.near.flatMap((film) => {
      const id = canvasId(film, this.ids), place = id === undefined ? null : placeOf(id)
      const node = place && (place.hosts[hosts.length] ?? place.node)
      return node?.graph === graph ? [rectOf(boxOf(node))] : []
    })
    const home = homeOf(near, groups)
    const own = home < 0 && nodes.length + parts.length > 1 && block.title !== ''
    const first = !graph.nodes.length
    const spot = placeBlock([w, h], graph.nodes.map((n) => rectOf(boxOf(n))), groups, home)
    if (own) spot.at = [spot.at[0] + PAD, spot.at[1] + TITLE]
    const at = (pos: [number, number]): [number, number] => [pos[0] - x + spot.at[0], pos[1] - y + spot.at[1]]
    for (const json of nodes) {
      const node = addNode(graph, json, at(json.pos))
      this.ids[(scope ? scope + ':' : '') + node.id] = filmIdOf(node)!
    }
    for (const p of parts) this.made.push({ host: addPart(graph, p.id, p.name, at(p.pos)), pictures: p.pictures })
    for (const g of block.groups) addGroup(graph, g.title, [...at([g.bounding[0], g.bounding[1]]), g.bounding[2], g.bounding[3]], g.color)
    if (own) addGroup(graph, block.title, [spot.at[0] - PAD, spot.at[1] - TITLE, w + 2 * PAD, h + TITLE + PAD], '#5b5b9e')
    if (spot.group) {
      const g = graph.groups[home]
      g.pos = [spot.group[0], spot.group[1]]
      g.size = [spot.group[2], spot.group[3]]
    }
    if (first && hosts.length) {
      const { inputNode, outputNode } = graph as Subgraph
      inputNode.pos = [spot.at[0] - 280, spot.at[1]]
      outputNode.pos = [spot.at[0] + w + 160, spot.at[1]]
    }
  }

  set (film: string, input: string, value: unknown): void {
    const target = writableWidget(this.place(film), input)
    if (!target) throw new Error(`node ${film} has no field ${input} on the page`)
    setWidgetValue(target.node, target.widget, value)
    if (target.widget.value !== value) target.widget.value = value as Widget['value']
  }
}

function refit (node: ComfyNode, fitted: number): void {
  const by = node.computeSize()[1] - node.size[1]
  if (by > 0 || node.size[1] <= fitted + 2) grow(node, by)
}

function grow (node: ComfyNode, by: number): void {
  const graph = node.graph!, bottom = node.pos[1] + node.size[1]
  node.setSize([node.size[0], node.size[1] + by])
  if (by <= 0) return
  const frame = graph.groups.find((g) => inside([g.pos[0], g.pos[1], g.size[0], g.size[1]], { ...boxOf(node), size: [node.size[0], node.size[1] - by] } as ComfyNode))
  const [left, right] = frame ? [frame.pos[0], frame.pos[0] + frame.size[0]] : [node.pos[0], node.pos[0] + node.size[0]]
  const below = (x: number, y: number, w: number) => y >= bottom && x < right && x + w > left
  const frames = graph.groups.filter((g) => g !== frame && below(g.pos[0], g.pos[1], g.size[0]))
  const held = (n: ComfyNode) => frames.some((g) => inside([g.pos[0], g.pos[1], g.size[0], g.size[1]], n))
  const moved = graph.nodes.filter((n) => n !== node && (held(n) || below(n.pos[0], n.pos[1] - NODE_TITLE, n.size[0])))
  for (const n of moved) n.pos = [n.pos[0], n.pos[1] + by]
  for (const g of frames) g.pos = [g.pos[0], g.pos[1] + by]
  if (frame) frame.size = [frame.size[0], frame.size[1] + by]
}

const inside = ([x, y, w, h]: Rect, n: ComfyNode) =>
  n.pos[0] >= x && n.pos[1] - NODE_TITLE >= y && n.pos[0] + n.size[0] <= x + w && n.pos[1] + n.size[1] <= y + h

function removeNode ({ node, hosts }: Place): void {
  const graph = node.graph!
  const frames = graph.groups.filter((g) => inside([g.pos[0], g.pos[1], g.size[0], g.size[1]], node))
  graph.remove(node)
  for (const g of frames) if (!graph.nodes.some((n) => inside([g.pos[0], g.pos[1], g.size[0], g.size[1]], n))) graph.remove(g)
  for (const host of [...hosts].reverse()) {
    if (!host.graph || subgraphOf(host)!.nodes.length) return
    host.graph.remove(host)
  }
}

export function change (m: Change, ids: Ids): void {
  const c = new Changing(ids)
  const kept = idleSockets()
  for (const [old, name] of m.rename) {
    const host = levelOf(old).hosts.at(-1)!
    host.title = name.slice(name.lastIndexOf('/') + 1)
  }
  for (const id of m.remove) c.take(id)
  for (const b of m.blocks) c.add(b)
  for (const [id, title] of m.title) {
    const { node } = c.place(id)
    node.title = title || typeTitle(node)
  }
  for (const [id, input] of m.unlink) unlink(c.place(id), input)
  const forms = [...new Set(m.set.map(([id]) => id))].map((id) => c.place(id).node).filter((n) => n.comfyClass === 'C2V_CompositionParams')
  const fitted = forms.map((n) => n.computeSize()[1])
  for (const [id, input, value] of m.set) c.set(id, input, value)
  forms.forEach((n, i) => refit(n, fitted[i]))
  for (const [id, shown, by] of m.open) {
    const node = c.place(id).node
    if (!!node.showAdvanced === shown) continue
    node.showAdvanced = shown
    grow(node, shown ? by : -by)
  }
  const order = new Intl.Collator('en', { numeric: true })
  for (const [id, input, from, slot] of [...m.links].sort((a, b) => order.compare(a[1], b[1]))) link(c.place(from), from, slot, c.place(id), input)
  for (const place of c.gone) removeNode(place)
  dropIdleSockets(kept)
  for (const { host, pictures } of c.made) if (host.graph) host.setSize([HOST_WIDTH, host.computeSize()[1] + HOST_FOOTER + pictures])
  if (!levels().some((l) => l.graph === app.canvas.graph)) app.canvas.setGraph(rootGraph())
}
