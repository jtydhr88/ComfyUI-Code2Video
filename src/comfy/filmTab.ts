import { filmIds, type Ids, lastOf, renamed, scopeOf } from '../core/filmIds'
import type { ApiPrompt } from '../core/types'
import { app, checkState, type ComfyNode, type GraphJson, type OpenWorkflow, tracker } from './app'
import { type Change, change, changesNodes, filmIdOf, setFilmId } from './filmSteps'
import { givenTitle, levels, rootGraph } from './graph'

interface Mark { film: string; copy: string; step: number }

export interface Tab { shown: boolean; title?: string; mark?: Mark | null; prompt?: ApiPrompt; graph?: GraphJson }

export interface Steps extends Change { copy: string | null; mark: Mark; delivers: boolean; joins: boolean }

const KEY = 'code2video'
let round: { workflow: OpenWorkflow | null | undefined; after: GraphJson | null | undefined; delivered: boolean } | null = null
let seen: { workflow: OpenWorkflow | null | undefined; ids: Ids } | null = null

const store = () => app.extensionManager.workflow
const markIn = (extra: Record<string, unknown> | null | undefined) => extra?.[KEY] as Mark | undefined

function states (): GraphJson[] {
  const t = tracker()
  return t ? [t.initialState, t.activeState, ...t.undoQueue, ...t.redoQueue].filter((s) => !!s) : []
}

function stamp (mark: Mark): void {
  rootGraph().extra[KEY] = mark
  for (const s of states()) s.extra = { ...s.extra, [KEY]: mark }
}

function keepIds (named: Map<ComfyNode, string>): void {
  const given = new Map([...named].filter(([node, id]) => filmIdOf(node) !== id).map(([node, id]) => [String(node.id), id]))
  if (!given.size) return
  for (const [node, id] of named) setFilmId(node, id)
  for (const s of states()) {
    for (const n of [...s.nodes, ...(s.definitions?.subgraphs ?? []).flatMap((d) => (d as unknown as GraphJson).nodes)]) {
      const id = given.get(String(n.id))
      if (id !== undefined) setFilmId(n as Parameters<typeof setFilmId>[0], id)
    }
  }
}

export async function readTab (film?: string): Promise<Tab> {
  const mark = markIn(rootGraph().extra)
  if (film && mark?.film !== film) return { shown: false }
  const prompt = (await app.graphToPrompt()).output as ApiPrompt
  const at = new Map(levels().map((l) => [l.id, l]))
  const nodes = Object.keys(prompt).map((id) => ({ id, level: at.get(scopeOf(id)), node: at.get(scopeOf(id))?.graph.getNodeById(lastOf(id) as ComfyNode['id']) }))
  const ids = filmIds(nodes.map(({ id, node }) => ({ id, known: node ? filmIdOf(node) : undefined })))
  for (const { id, level, node } of nodes) prompt[id]._meta = { ...prompt[id]._meta, title: node ? givenTitle(node) : undefined, part: level?.part ?? '' }
  seen = { workflow: store().activeWorkflow, ids }
  if (mark) {
    const named = new Map<ComfyNode, string>()
    for (const { id, node } of nodes) if (node && !named.has(node)) named.set(node, ids[id])
    keepIds(named)
  }
  return {
    shown: true,
    title: store().activeWorkflow?.filename ?? '',
    mark: mark ? { film: mark.film, copy: mark.copy, step: mark.step } : null,
    prompt: renamed(prompt, ids),
    graph: rootGraph().serialize() as unknown as GraphJson,
  }
}

async function filmTab (film: string): Promise<OpenWorkflow | undefined> {
  const tabs = store().openWorkflows
  for (const w of tabs) if (!w.isLoaded && w.path.startsWith('workflows/Code2Video/')) await w.load()
  return tabs.find((w) => markIn(w.activeState?.extra)?.film === film)
}

export async function showTab (film: string, was: string | null, name: string): Promise<Tab> {
  if (markIn(rootGraph().extra)?.film !== film) {
    const tab = await filmTab(film)
    if (!tab) return { shown: false }
    await app.loadGraphData(tab.activeState!, true, true, tab)
  }
  const tab = store().activeWorkflow
  if (tab && was !== name && tab.filename === was) await store().renameWorkflow(tab, `workflows/Code2Video/${name}.json`)
  return readTab(film)
}

export async function openTab (title: string, graph: GraphJson): Promise<Tab> {
  await store().syncWorkflows()
  await app.loadGraphData(graph, true, true, title)
  return readTab(markIn(graph.extra)!.film)
}

export async function applySteps (m: Steps): Promise<Tab> {
  const mark = markIn(rootGraph().extra)
  const same = m.copy ? mark?.copy === m.copy : seen?.workflow === store().activeWorkflow
  if (!same || !seen) throw new Error('another workflow came to the front of the page meanwhile: call the tool again')
  const ids = { ...seen.ids }
  const t = tracker()
  if (changesNodes(m)) {
    checkState()
    const joins = round?.workflow === store().activeWorkflow && round?.after === t?.activeState && (m.delivers || (m.joins && !round?.delivered))
    const before = t?.undoQueue.at(-1)
    t?.beforeChange()
    let failed = true
    try {
      change(m, ids)
      failed = false
      rootGraph().extra[KEY] = m.mark
    } finally {
      t?.afterChange()
      if (failed && t?.undoQueue.at(-1) !== before) await t?.undo()
    }
    if (joins && t?.undoQueue.at(-1) !== before) t?.undoQueue.pop()
    round = { workflow: store().activeWorkflow, after: t?.activeState, delivered: false }
    rootGraph().setDirtyCanvas(true, true)
  }
  if (m.delivers && round) round.delivered = true
  stamp(m.mark)
  return readTab(m.mark.film)
}
