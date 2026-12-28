import { describe, expect, it, vi } from 'vitest'

vi.mock('../../src/comfy/app', () => ({
  app: {},
  api: {},
  chain: (a: ((...x: unknown[]) => void) | undefined, b: (...x: unknown[]) => void) => (...x: unknown[]) => { a?.(...x); b(...x) },
  checkState: () => {},
  setting: (_: string, fallback: unknown) => fallback,
}))
vi.mock('../../src/comfy/composition', () => ({ declared: { value: {} }, refreshCompositions: () => {}, installComposition: () => {}, previewClient: {} }))

import type { ComfyNode, Widget } from '../../src/comfy/app'
import { showPromotedWidgets } from '../../src/comfy/promotedWidgets'

type Shown = Widget & { element?: HTMLElement }

function promoted () {
  const events = new EventTarget()
  const widget = { name: 'src', type: 'C2V_FILE', value: 'input:a.png', options: { c2v: { type: 'C2V_FILE', spec: { files: 'image', accept: '.png', folder: '' } } } } as unknown as Shown
  const node = { id: 1, widgets: [widget], inputs: [], isSubgraphNode: () => true, isInputConnected: () => false, size: [300, 100], computeSize: () => [300, 100], setSize: () => {}, setDirtyCanvas: () => {}, subgraph: { events } } as unknown as ComfyNode
  showPromotedWidgets(node)
  events.dispatchEvent(new CustomEvent('widget-promoted', { detail: { widget, subgraphNode: node } }))
  document.body.append(widget.element!)
  return { widget, text: () => widget.element!.querySelector<HTMLInputElement>('[data-part="file-text"]') }
}

describe('a file input promoted to a subgraph node', () => {
  it('shows the picker with the value the widget has, also after a change from outside', async () => {
    const { widget, text } = promoted()
    widget.value = 'restored.png'
    await Promise.resolve()
    expect(text()!.value).toBe('restored.png')
    widget.value = 'b.png'
    widget.callback?.('b.png')
    await new Promise((r) => queueMicrotask(() => r(null)))
    await Promise.resolve()
    expect(text()!.value).toBe('b.png')
    widget.onRemove?.()
  })

  it('is not mounted when it was removed first', async () => {
    const { widget, text } = promoted()
    widget.onRemove?.()
    await Promise.resolve()
    expect(text()).toBeNull()
  })
})
