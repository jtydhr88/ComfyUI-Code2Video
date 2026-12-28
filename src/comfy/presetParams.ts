import { dropOldParams } from '../core/presetParams'
import { chain, type ComfyNode } from './app'
import { widgetOf } from './graph'

interface PresetSpec { presetInput?: string; presetParams?: Record<string, string[]> }
type Inputs = Record<string, [unknown, PresetSpec?]>

export function followPresets (node: ComfyNode): void {
  const def = (node.constructor as { nodeData?: { input?: Record<string, Inputs> } }).nodeData?.input
  for (const [name, [, spec]] of Object.values(def ?? {}).flatMap((inputs) => Object.entries(inputs ?? {}))) {
    const preset = spec?.presetInput && widgetOf(node, spec.presetInput)
    const params = widgetOf(node, name)
    if (!preset || !params) continue
    preset.callback = chain(preset.callback, () => {
      if (node.isInputConnected(node.inputs.findIndex((i) => i.name === 'custom_effect'))) return
      params.value = dropOldParams(String(params.value ?? ''), spec!.presetParams![String(preset.value)] ?? [])
    })
  }
}
