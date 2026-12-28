import { customRef } from 'vue'

import type { WidgetSpec } from '../vue/widgetHost'
import { chain, type ComfyNode, type Widget } from './app'
import { neededHeight, refit, touched } from './nodeSize'
import { VUE_WIDGETS, type WidgetType } from './vueWidgets'
import { widgetApp } from './widgetApp'
import { createHost } from './widgetHost'

type Shown = Widget & { element?: HTMLElement }
interface Ours { type: WidgetType; spec: WidgetSpec; drawn: (height: number) => void }

function mountOn (node: ComfyNode, widget: Shown, { type, spec, drawn }: Ours): void {
  const value = customRef<string>((track, trigger) => {
    widget.callback = chain(widget.callback, trigger)
    return {
      get: () => { track(); return String(widget.value ?? '') },
      set: (v) => { widget.value = v; trigger() },
    }
  })
  const def = VUE_WIDGETS[type]
  const { element, unmount } = widgetApp({
    component: def.component, value, host: createHost(node, widget.name, spec, () => touched(node)), minHeight: def.minHeight, measured: def.measured,
    onResize: (now) => {
      const before = neededHeight(node)
      drawn(now)
      refit(node, before)
    },
  })
  widget.element = element
  widget.onRemove = chain(widget.onRemove, unmount)
}

export function showPromotedWidgets (node: ComfyNode): void {
  if (!node.isSubgraphNode()) return
  node.subgraph.events.addEventListener('widget-promoted', ({ detail }) => {
    if (detail.subgraphNode !== node) return
    for (const w of node.widgets as Shown[]) {
      const ours = (w.options as { c2v?: Ours } | undefined)?.c2v
      if (ours && !w.element && !VUE_WIDGETS[ours.type].install) mountOn(node, w, ours)
    }
  })
}
