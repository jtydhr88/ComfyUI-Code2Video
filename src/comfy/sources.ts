import type { Choice } from '../core/choices'
import { EASINGS } from '../core/easing'
import { type Field, type Row } from '../core/fields'
import { parseParams } from '../core/paramsDoc'
import { readRows } from '../core/rows'
import { uniformFields } from '../core/uniforms'
import { CHANNELS, TILE_PROPERTIES } from '../nodes/channels'
import { fieldLabel } from '../vue/i18n'
import { type ComfyNode, setting } from './app'
import { anchorNames } from './anchorNames'
import { declared } from './composition'
import { forms, type ModelNames, namesIn, type RegionNames } from './forms'
import { widgetOf } from './graph'
import { hiddenOn } from './nodeState'
import { above, allNodes, makerOf, originOf, originType } from './upstream'

export const textOf = (node: ComfyNode, input: string) => String(widgetOf(node, input)?.value ?? '').trim()
const locale = () => String(setting('Comfy.Locale', 'en'))
const plain = (all: readonly string[]): Choice[] => all.map((value) => ({ value }))
const named = (all: readonly string[], owner?: string): Choice[] => all.map((value) => ({ value, label: fieldLabel(locale(), value, owner) }))
const owned = (kind: 'effects' | 'transitions' | 'shaders', id: string): Field[] => (forms.value?.[kind][id] ?? []).map((f) => ({ ...f, owner: `${kind}.${id}` }))

export function inputLabel (node: ComfyNode, name: string): string {
  const slot = node.inputs?.find((i) => i.name === name)
  return widgetOf(node, name)?.label || slot?.label || slot?.localized_name || fieldLabel(locale(), name)
}

function customFields (node: ComfyNode): Field[] | null {
  const from = originOf(node, 'custom_effect')
  if (!from) return null
  try {
    return readRows(textOf(from.node, 'params'), { kind: 'named' }).map((r) => ({ ...r, name: String(r.name) }) as unknown as Field)
  } catch {
    return []
  }
}

const effectFields = (node: ComfyNode) => customFields(node) ?? owned('effects', textOf(node, 'effect'))

function paramFields (node: ComfyNode, input: string): Field[] {
  const maker = [...above(node, [input])].find((n) => n.comfyClass === 'C2V_CompositionParams')
  return maker ? parseParams(textOf(maker, 'params'), locale().slice(0, 2)).params : []
}

export function fieldsFor (node: ComfyNode, source: string, row: Row = {}): Field[] {
  void declared.value
  if (source === 'effect') return effectFields(node).filter((f) => (f.type as string) !== 'image')
  if (source === 'uniforms') return textOf(node, 'code') ? uniformFields(textOf(node, 'code')) : owned('shaders', textOf(node, 'preset'))
  if (source === 'transition') return owned('transitions', String(row.preset ?? textOf(node, 'transition')))
  if (source === 'channels') return CHANNELS
  if (source === 'values') return paramFields(node, node.inputs?.some((i) => i.name === 'source') ? 'source' : 'composition')
  return []
}

function propertiesOf (node: ComfyNode, input: string): Choice[] {
  const maker = makerOf(node, input)
  const solid = originType(node, input) === 'C2V_OBJECT3D'
  const own = maker ? forms.value?.animate[maker.comfyClass ?? ''] ?? [] : []
  const hidden = maker ? hiddenOn(maker) : new Set()
  return [
    ...named((solid ? forms.value?.transform3d : forms.value?.transform) ?? []),
    ...own.filter((n) => !hidden.has(n)).map((n) => ({ value: `params.${n}`, label: inputLabel(maker!, n) })),
  ]
}

const layerIds = (): { id: string; maker: ComfyNode | null }[] => allNodes().filter((n) => n.comfyClass === 'C2V_LayerId').map((n) => ({ id: textOf(n, 'id'), maker: makerOf(n, 'layer') }))

export function modelFile (node: ComfyNode): string {
  const from = originOf(node, 'model_3d')
  return (from ? textOf(from.node, 'model_file') : textOf(node, 'src')).replace(/ \[input\]$/, '')
}

async function modelNames (node: ComfyNode): Promise<ModelNames> {
  const script = textOf(node, 'script')
  if (script) return { clips: [], parts: [...new Set([...script.matchAll(/^\s*([A-Za-z_]\w*)\s*=/gm), ...script.matchAll(/group\("([^"]+)"/g)].map((m) => m[1]))] }
  const file = modelFile(node)
  const src = !file || /^(input|output|temp|sha256):/.test(file) ? file : `input:${file}`
  return (src && await namesIn<ModelNames>('model', src)) || { clips: [], parts: [] }
}

export async function regionNames (node: ComfyNode): Promise<RegionNames> {
  const file = textOf(node, 'src')
  const src = !file || /^(input|output|temp|sha256):/.test(file) ? file : `input:${file}`
  return await namesIn<RegionNames>('regions', src, textOf(node, 'id_key')) ?? { regions: [], keys: [] }
}

function wordsIn (text: string): Choice[] {
  const spoken = [...text.matchAll(/"(?:text|word)"\s*:\s*"([^"]+)"/g)].map((m) => m[1].trim())
  return plain([...new Set(spoken.length ? spoken : text.replace(/<[^>]*>|[\d:.,]+ --> [\d:.,]+/g, ' ').match(/\p{L}[\p{L}'-]*/gu) ?? [])])
}

function drivenBy (node: ComfyNode): Choice[] {
  if (node.comfyClass !== 'C2V_Effect') return (forms.value?.driven[node.comfyClass ?? ''] ?? []).map((value) => ({ value, label: inputLabel(node, value) }))
  const custom = customFields(node)
  if (custom) return named(custom.filter((f) => f.type !== 'enum' && (f.type as string) !== 'image').map((f) => f.name))
  const effect = textOf(node, 'effect')
  return named(forms.value?.effectDriven[effect] ?? [], `effects.${effect}`)
}

const SOURCES: Record<string, (node: ComfyNode, row: Row) => Choice[] | Promise<Choice[]>> = {
  easings: () => plain(EASINGS),
  properties: (node) => propertiesOf(node, 'target'),
  layerProperties: (node) => propertiesOf(node, 'layer'),
  tileProperties: () => named(TILE_PROPERTIES),
  layerIds: () => layerIds().map(({ id, maker }) => ({ value: id, label: maker ? `${id} (${maker.title})` : id })),
  anchors: async (node) => {
    const measured = originOf(node, 'layer') ? makerOf(node, 'layer') : layerIds().find((l) => l.id === textOf(node, 'layer_id'))?.maker
    return measured ? plain(await anchorNames(measured)) : []
  },
  clips: async (node) => plain((await modelNames(node)).clips),
  parts: async (node) => plain((await modelNames(node)).parts),
  scenes: () => {
    const scenes = layerIds().filter(({ maker }) => maker?.comfyClass === 'C2V_3DScene')
    const count = allNodes().filter((n) => n.comfyClass === 'C2V_3DScene').length
    return [...scenes.map(({ id }) => ({ value: id })), ...Array.from({ length: count }, (_, i) => ({ value: String(i) }))]
  },
  formParams: (node) => paramFields(node, 'params').map((f) => ({ value: f.name, label: f.label })),
  imageParams: (node) => plain(effectFields(node).filter((f) => (f.type as string) === 'image').map((f) => f.name)),
  driven: drivenBy,
  declared: (node) => {
    try {
      return plain(readRows(textOf(node, 'params'), { kind: 'named' }).map((r) => String(r.name)))
    } catch {
      return []
    }
  },
  terms: (node) => plain([...new Set([...textOf(node, 'latex').matchAll(/\\class\{([^}]+)\}/g)].map((m) => m[1])), 'rest']),
  words: (node) => wordsIn(textOf(originOf(node, 'timings')?.node ?? node, originOf(node, 'timings') ? 'value' : 'timings')),
  regions: async (node) => (await regionNames(node)).regions.map(([value, label]) => ({ value, label })),
  regionKeys: async (node) => plain((await regionNames(node)).keys),
  transitions: (node) => plain((widgetOf(node, 'transition')?.options as { values?: string[] } | undefined)?.values ?? Object.keys(forms.value?.transitions ?? {})),
}

export async function choicesFor (node: ComfyNode, source: string, row: Row = {}): Promise<Choice[]> {
  return SOURCES[source](node, row)
}
