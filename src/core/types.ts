export interface InputRef {
  node: string
  input: string
  value?: unknown
  offset?: number
  editable?: boolean
  why?: string
  linked?: unknown
  auto?: boolean
  scale?: number | null
}

export interface LayerSource {
  node: string
  class_type?: string
  derived_by: string[]
  start: InputRef | null
  duration: InputRef | null
}

export interface DescribedLayer {
  path: string
  parent: string | null
  depth: number
  kind: string
  id: string | null
  name: string | null
  text?: string
  start: number
  end: number
  local_start: number
  duration: number | null
  stale?: boolean
  chain: { kind: string; node: string | null }[]
  source?: LayerSource | null
}

export interface AudioTrackInfo {
  index: number
  node: string | null
  src: string | null
  start: number
  duration: number | null
  loop: boolean
  start_input: InputRef | null
}

export interface NativeInfo {
  available: boolean
  covered: boolean
  uncovered: { label?: string; what?: string; reason?: string }[]
  message: string
}

export interface Told { level: 'error' | 'warning' | 'info'; node: string | null; title: string; input: string; text: string }

export interface PreviewInfo {
  id: string | null
  width: number
  height: number
  fps: number
  frames: number
  duration: number
  audio: boolean
  layers: DescribedLayer[]
  audio_tracks?: AudioTrackInfo[]
  native: NativeInfo
  composition?: Record<string, unknown>
  composition_node?: string | null
  node?: string
  valid?: boolean
  issues?: { level: string; path: string; message: string; fix?: string }[]
  findings?: string[]
  told?: Told[]
  warnings?: string[]
  stale?: { node: string; class_type: string; reason: string }[]
  params?: Record<string, unknown>
  poster?: { t: number; url: string } | null
}

export type ApiPrompt = Record<string, { class_type: string; inputs: Record<string, unknown>; _meta?: { title?: string; part?: string } }>

export interface InputEdit {
  node: string
  input: string
  value: unknown
  before?: unknown
}

export interface ReorderEdit {
  node: string
  group: string
  order: number[]
}

export interface EditBatch {
  label: string
  inputs: InputEdit[]
  reorder?: ReorderEdit
}
