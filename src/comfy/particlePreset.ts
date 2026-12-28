import { presetValues } from '../core/particlePreset'
import { chain, type ComfyNode } from './app'
import { forms } from './forms'
import { widgetOf } from './graph'

const PICTURES = { emitter: 'emitter_image', sprite: 'sprite_image' }

export function followParticlePreset (node: ComfyNode): void {
  if (node.comfyClass !== 'C2V_ParticlesLayer') return
  const widgets = (node.widgets ?? []).filter((w) => w.serialize !== false && !node.widgets!.some((x) => x.linkedWidgets?.includes(w)))
  const defaults = Object.fromEntries(widgets.map((w) => [w.name, w.value]))
  const given = new Set<string>()
  let writing = false
  const write = (name: string, value: unknown) => {
    const w = widgetOf(node, name)
    if (!w || w.value === value) return
    w.value = value as typeof w.value
    w.callback?.(w.value)
  }
  for (const w of widgets) {
    w.callback = chain(w.callback, () => {
      if (writing) return
      if (!given.size) queueMicrotask(() => given.clear())
      given.add(w.name)
      if (w.name !== 'preset') return
      writing = true
      for (const [name, value] of Object.entries(presetValues(defaults, forms.value?.particles[String(w.value)] ?? {}))) if (!given.has(name)) write(name, value)
      writing = false
    })
  }
  node.onConnectionsChange = chain(node.onConnectionsChange, () => queueMicrotask(() => {
    for (const [name, picture] of Object.entries(PICTURES)) {
      const i = node.inputs.findIndex((x) => x.name === picture)
      if (i >= 0 && node.isInputConnected(i)) write(name, 'image')
    }
  }))
}
