import { shallowRef } from 'vue'

import type { Field } from '../core/fields'
import { api } from './app'

export interface Forms {
  effects: Record<string, Field[]>
  transitions: Record<string, Field[]>
  shaders: Record<string, Field[]>
  driven: Record<string, string[]>
  effectDriven: Record<string, string[]>
  transform: string[]
  transform3d: string[]
  animate: Record<string, string[]>
  particles: Record<string, Record<string, unknown>>
}

export const forms = shallowRef<Forms | null>(null)

async function get<T> (route: string): Promise<T> {
  const r = await api.fetchApi(`/code2video/${route}`)
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  return r.json()
}

export async function loadForms (): Promise<void> {
  forms.value = await get<Forms>('forms')
}

export interface Fonts { bundled: string[]; installed: string[] }

export const allFonts = () => get<Fonts>('fonts')

export interface ModelNames { clips: string[]; parts: string[] }
export interface RegionNames { regions: [string, string][]; keys: string[] }

export async function namesIn<T> (kind: 'model' | 'regions', src: string, key = ''): Promise<T | null> {
  return get<T>(`names?${new URLSearchParams({ kind, src, key })}`).catch(() => null)
}
