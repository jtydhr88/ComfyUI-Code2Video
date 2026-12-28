import { inject, type InjectionKey, type Ref } from 'vue'

import type { Choice } from '../core/choices'
import type { Field, Row } from '../core/fields'
import type { PreviewInfo } from '../core/types'

export interface WidgetSpec {
  default?: unknown
  tooltip?: string
  advanced?: boolean
  [key: string]: unknown
}

export interface WidgetHost {
  nodeId: () => string
  comfyClass: string
  inputName: string
  label: Readonly<Ref<string>>
  spec: WidgetSpec
  linked: Readonly<Ref<boolean>>
  sibling: <T>(name: string) => Ref<T | undefined>
  inputLinked: (name: string) => Readonly<Ref<boolean>>
  connected: (group: string) => Readonly<Ref<number>>
  choices: (source: string, row?: Row) => Promise<Choice[]>
  fields: (source: string, row?: Row) => Field[]
  canPick: boolean
  pickPoint: (from: [number, number]) => Promise<[number, number] | null>
  param: (name: string) => unknown
  commit: () => void
  preview: () => void
  describe: () => Promise<PreviewInfo | null>
  frameUrl: (id: string, t: number, maxSide?: number) => string
  files: (kind: string) => Promise<string[]>
  fonts: () => Promise<{ bundled: string[]; installed: string[] }>
  upload: (file: File, folder: string) => Promise<string>
  thumbnail: (path: string) => string
  warn: (message: string) => void
}

export const WIDGET_HOST: InjectionKey<WidgetHost> = Symbol('c2v-widget-host')

export function useWidgetHost (): WidgetHost {
  const host = inject(WIDGET_HOST)
  if (!host) throw new Error('useWidgetHost outside a Code2Video widget')
  return host
}
