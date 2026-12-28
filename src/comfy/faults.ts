import type { Told } from '../core/types'
import { app, type ComfyNode } from './app'
import { placeOf, widgetOf } from './graph'

const marked = new Map<ComfyNode, HTMLElement[]>()

function mark (el: Element | null | undefined, level: string, into: HTMLElement[]): void {
  if (!(el instanceof HTMLElement)) return
  el.dataset.c2vFault = level
  into.push(el)
}

const inputIn = (node: ComfyNode, text: string) => [...text.matchAll(/'(\w+)'|\b(\w+):/g)].map((m) => m[1] ?? m[2]).find((n) => widgetOf(node, n))

export function markFaults (owner: ComfyNode, told: Omit<Told, 'title'>[]): void {
  for (const el of marked.get(owner) ?? []) delete el.dataset.c2vFault
  const now: HTMLElement[] = []
  for (const { level, node: id, input, text } of told) {
    const place = id && level !== 'info' ? placeOf(id) : null
    const seen = place && [...place.hosts, place.node].find((n) => n.graph === app.canvas.graph)
    if (!seen) continue
    const el = document.querySelector(`[data-node-id="${CSS.escape(String(seen.id))}"]`)
    mark(el, level, now)
    const name = seen === place.node && (input || inputIn(place.node, text))
    if (name) mark(el?.querySelector(`[data-widget-name="${CSS.escape(name)}"]`), level, now)
  }
  marked.set(owner, now)
}
