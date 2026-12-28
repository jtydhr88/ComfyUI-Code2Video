import { app, chain, type ComfyNode, setting, type Widget } from './app'
import { TALL } from '../nodes/widgets'

const SLOT = 20
const ROW = 24
const TEXT = 32
const AREA = 62
const GAP = 4
const FRAME = 14
const FOOTER = 24
const ROOMY = 110

export const fresh = new WeakSet<ComfyNode>()
export const opened = new WeakSet<ComfyNode>()

export function touched (node: ComfyNode): void {
  if (!app.configuringGraph) opened.delete(node)
}

export function openAsSaved (node: ComfyNode): void {
  const mine = () => touched(node)
  for (const w of node.widgets ?? []) w.callback = chain(w.callback, mine)
  node.onConnectionsChange = chain(node.onConnectionsChange, mine)
  node.onConfigure = chain(node.onConfigure, () => { opened.add(node) })
}

const isArea = (w: Widget) => w.type === 'customtext'

function shown (node: ComfyNode, w: Widget): boolean {
  if (w.hidden) return false
  if (!w.advanced || node.showAdvanced || setting('Comfy.Node.AlwaysShowAdvancedWidgets', false)) return true
  const i = node.inputs?.findIndex((x) => x.widget?.name === w.name) ?? -1
  return i >= 0 && node.isInputConnected(i)
}

function rowHeight (w: Widget): number {
  if (isArea(w)) return AREA
  const least = (w.options as { getMinHeight?: () => number }).getMinHeight?.()
  return least ?? (w.type === 'text' || w.type === 'string' ? TEXT : ROW)
}

function advancedSocket (node: ComfyNode, name: string): boolean {
  const input = (node.constructor as { nodeData?: { input?: Record<string, Record<string, [unknown, { advanced?: boolean }?]>> } }).nodeData?.input ?? {}
  return !!Object.values(input).find((group) => group?.[name])?.[name][1]?.advanced
}

const paired = (node: ComfyNode) => new Set(node.widgets?.flatMap((w) => w.linkedWidgets ?? []))

const visible = (node: ComfyNode) => {
  const extras = paired(node)
  return (node.widgets ?? []).filter((w) => !extras.has(w) && shown(node, w))
}

export function neededHeight (node: ComfyNode): number {
  const groups = new Set(node.inputs?.filter((i) => i.name.includes('.')).map((i) => i.name.split('.')[0]))
  const sockets = (node.inputs ?? []).filter((x, i) => !x.widget && !groups.has(x.name) && (node.showAdvanced || node.isInputConnected(i) || !advancedSocket(node, x.name)))
  const rows = visible(node).map(rowHeight)
  const footer = (node.widgets ?? []).some((w) => w.advanced) || (node.inputs ?? []).some((x) => !x.widget && advancedSocket(node, x.name))
  return FRAME + (footer ? FOOTER : 0) + SLOT * Math.max(sockets.length, node.outputs?.length ?? 0) + rows.reduce((h, r) => h + r + GAP, 0)
}

export function openHeight (node: ComfyNode): number {
  const extra = visible(node).filter(isArea).reduce((h, w) => h + (TALL[`${node.comfyClass}.${w.name}`] ?? ROOMY) - AREA, 0)
  return neededHeight(node) + extra
}

export function refit (node: ComfyNode, before: number, settled = true): void {
  if (app.configuringGraph || opened.has(node)) return node.setDirtyCanvas(true, true)
  const need = neededHeight(node), [width, height] = node.size
  const roomy = settled && visible(node).some((w) => isArea(w) || rowHeight(w) >= 200)
  const next = need > before ? roomy ? height + need - before : height : height <= before + 2 || roomy ? height + need - before : height
  if (Math.max(need, next) !== height) node.setSize([width, Math.max(need, next)])
  node.setDirtyCanvas(true, true)
}
