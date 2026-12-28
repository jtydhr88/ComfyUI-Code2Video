import { SHOWN } from '../nodes/shown'
import { chain, type ComfyNode, type Widget } from './app'
import { hiddenOn } from './nodeState'
import { fresh, neededHeight, openHeight, refit } from './nodeSize'

type Slot = ComfyNode['inputs'][number]
const kept = new WeakSet<Widget>()
const away = new WeakMap<ComfyNode, Map<string, Slot>>()

export function bringInput (node: ComfyNode, name: string): void {
  const slot = away.get(node)?.get(name)
  if (!slot) return
  away.get(node)!.delete(name)
  if (node.inputs.some((i) => i.name === name)) return
  const { type, shape, localized_name, label } = slot
  node.addInput(name, type, { shape, localized_name, label })
}

function takeInput (node: ComfyNode, name: string): void {
  const i = node.inputs.findIndex((x) => x.name === name)
  if (i < 0 || node.isInputConnected(i)) return
  away.get(node)!.set(name, node.inputs[i])
  node.removeInput(i)
}

function apply (node: ComfyNode): void {
  const hidden = hiddenOn(node)
  for (const w of node.widgets ?? []) {
    const gone = hidden.has(w.name)
    if (!!w.hidden === gone || !managed(node, w.name)) continue
    w.hidden = gone
    if (gone && w.advanced) kept.add(w)
    if (kept.has(w)) w.advanced = !gone
  }
  for (const name of [...away.get(node)!.keys()]) if (!hidden.has(name)) bringInput(node, name)
}

function tidy (node: ComfyNode): void {
  for (const name of hiddenOn(node)) if (!node.widgets?.some((w) => w.name === name)) takeInput(node, name)
}

const managed = (node: ComfyNode, name: string) => SHOWN[node.comfyClass!].some(([names]) => names.split(' ').includes(name))

export function followChoices (node: ComfyNode): void {
  if (SHOWN[node.comfyClass ?? '']) {
    away.set(node, new Map())
    const fitting = (change: () => void) => {
      const [width] = node.size
      const before = neededHeight(node)
      change()
      if (neededHeight(node) !== before) refit(node, before)
      if (node.size[0] !== width) node.setSize([width, node.size[1]])
    }
    let due = false
    const later = () => {
      if (due) return
      due = true
      queueMicrotask(() => {
        due = false
        if (node.graph) fitting(() => { apply(node); tidy(node) })
      })
    }
    const update = () => {
      fitting(() => apply(node))
      later()
    }
    for (const w of node.widgets ?? []) w.callback = chain(w.callback, update)
    node.onConnectionsChange = chain(node.onConnectionsChange, later)
    node.onAfterGraphConfigured = chain(node.onAfterGraphConfigured, () => { apply(node); tidy(node) })
    update()
  }
  fresh.add(node)
  node.onConfigure = chain(node.onConfigure, () => { fresh.delete(node) })
  node.setSize([node.size[0], openHeight(node)])
}
