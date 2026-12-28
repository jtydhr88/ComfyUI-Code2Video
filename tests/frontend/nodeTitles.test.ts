import { beforeEach, describe, expect, it, vi } from 'vitest'

const { app } = vi.hoisted(() => ({ app: {} as Record<string, unknown> }))
vi.mock('../../src/comfy/app', () => ({ app, api: {}, checkState: () => {}, tracker: () => undefined }))

import type { ComfyNode } from '../../src/comfy/app'
import { type Change, change, changesNodes } from '../../src/comfy/filmSteps'
import { readTab } from '../../src/comfy/filmTab'

class TextLayer {
  static title = '文字图层'
  title = TextLayer.title
  inputs = []
  constructor (readonly id: number, readonly properties: Record<string, unknown>) {}
  isSubgraphNode () { return false }
}

const nothing: Change = { rename: [], remove: [], unlink: [], set: [], title: [], links: [], open: [], blocks: [] }
let nodes: TextLayer[]

beforeEach(() => {
  nodes = [new TextLayer(1, { c2v_id: 'head' }), new TextLayer(2, { c2v_id: 'line' })]
  const graph = { nodes, extra: {}, getNodeById: (id: string) => nodes.find((n) => String(n.id) === id), serialize: () => ({}) }
  Object.assign(app, {
    rootGraph: graph, canvas: { graph }, extensionManager: { workflow: {} },
    graphToPrompt: async () => ({ output: Object.fromEntries(nodes.map((n) => [n.id, { class_type: 'C2V_TextLayer', inputs: {}, _meta: { title: n.title } }])) }),
  })
})

const titles = async () => Object.fromEntries(Object.entries((await readTab()).prompt!).map(([id, n]) => [id, n._meta!.title]))

describe('titles of nodes', () => {
  it('are set by an edit, and an empty one gives back the name of the type on this page', () => {
    change({ ...nothing, title: [['head', 'Headline'], ['line', 'Line']] }, { 1: 'head', 2: 'line' })
    expect(nodes.map((n) => n.title)).toEqual(['Headline', 'Line'])
    change({ ...nothing, title: [['head', '']] }, { 1: 'head', 2: 'line' })
    expect((nodes as unknown as ComfyNode[]).map((n) => n.title)).toEqual(['文字图层', 'Line'])
  })

  it('are read back only where a node has a name of its own', async () => {
    expect(await titles()).toEqual({ head: undefined, line: undefined })
    nodes[1].title = 'By hand'
    expect(await titles()).toEqual({ head: undefined, line: 'By hand' })
  })

  it('are a change by themselves', () => {
    expect(changesNodes(nothing)).toBe(false)
    expect(changesNodes({ ...nothing, title: [['head', '']] })).toBe(true)
  })
})
