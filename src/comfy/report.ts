import { app, chain, type ComfyNode, type Widget } from './app'

export function showReport (node: ComfyNode): void {
  const { widget } = app.widgets.STRING(node, 'report', ['STRING', { multiline: true }], app) as { widget: Widget }
  widget.options = { ...widget.options, read_only: true, serialize: false }
  widget.serialize = false
  node.onExecuted = chain(node.onExecuted, (out) => { widget.value = [(out as { text?: string | string[] }).text ?? ''].flat().join('\n') })
}
