import type { Bounds } from './scrub'
import { isColor } from './values'

export type FieldType = 'number' | 'int' | 'bool' | 'enum' | 'color' | 'fill' | 'vec2' | 'vec3' | 'vec4' | 'xyz' | 'string' | 'text' | 'json' | 'curve' | 'matrix' | 'pick' | 'map' | 'form' | 'any'

export interface Field {
  name: string
  type: FieldType
  label?: string
  owner?: string
  doc?: string
  tip?: string
  default?: unknown
  min?: number
  max?: number
  accepts?: Bounds
  step?: number
  unit?: string
  options?: (string | number)[]
  labels?: string[]
  source?: string
  of?: Field
  optional?: boolean
}

export type Row = Record<string, unknown>

const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isNumbers = (v: unknown, n: number) => Array.isArray(v) && v.length === n && v.every(isNumber)
const isRecord = (v: unknown): v is Row => typeof v === 'object' && v !== null && !Array.isArray(v)

export const VECTOR: Partial<Record<FieldType, number>> = { vec2: 2, vec3: 3, vec4: 4 }

export function fits (type: FieldType, v: unknown): boolean {
  const n = VECTOR[type]
  if (n) return isNumbers(v, n)
  if (type === 'number' || type === 'int') return isNumber(v)
  if (type === 'bool') return typeof v === 'boolean'
  if (type === 'xyz') return isRecord(v) && ['x', 'y', 'z'].every((k) => isNumber(v[k]))
  if (type === 'map' || type === 'form') return isRecord(v)
  if (type === 'color') return typeof v === 'string' && (v === '' || isColor(v))
  if (type === 'fill') return typeof v === 'string' || isRecord(v)
  if (type === 'string' || type === 'text' || type === 'pick' || type === 'enum') return typeof v === 'string'
  return true
}

export function typeOf (v: unknown): FieldType {
  if (isNumber(v)) return 'number'
  if (typeof v === 'boolean') return 'bool'
  if (typeof v === 'string') return isColor(v) ? 'color' : v.includes('\n') ? 'text' : 'string'
  return ([2, 3, 4] as const).map((n) => (isNumbers(v, n) ? `vec${n}` as FieldType : null)).find(Boolean) ?? 'json'
}

const EMPTY: Partial<Record<FieldType, unknown>> = {
  number: 0, int: 0, bool: false, color: '#ffffff', fill: '#ffffff', vec2: [0, 0], vec3: [0, 0, 0], vec4: [0, 0, 0, 0], xyz: { x: 0, y: 0, z: 0 }, map: {}, form: {},
}

export function chosenOption (f: Field, text: string): string | number {
  return f.options?.find((o) => String(o) === text) ?? text
}

export function firstValue (f: Field): unknown {
  if (f.default !== undefined && f.default !== null) return structuredClone(f.default)
  if (f.type === 'enum') return f.options?.[0] ?? ''
  return structuredClone(EMPTY[f.type] ?? '')
}

export function stepOf (f: Field): number {
  if (f.step) return f.step
  if (f.type === 'int' || f.unit === 'deg') return 1
  const most = Math.max(Math.abs(Number(f.default) || 0) * 20, 1)
  const span = Math.min(f.min !== undefined && f.max !== undefined ? f.max - f.min : most, most)
  return Math.min(1, 10 ** Math.floor(Math.log10(span / 100) + 1e-9))
}

export const UNITS: Record<string, string> = { deg: '°', rad: 'rad', s: 's' }

export function readRecord (text: string): { value: Row; error: string } {
  try {
    const value: unknown = JSON.parse(text.trim() || '{}')
    return isRecord(value) ? { value, error: '' } : { value: {}, error: '{"name": value}' }
  } catch (e) {
    return { value: {}, error: (e as Error).message }
  }
}

export function withField (row: Row, name: string, value: unknown): Row {
  if (value !== undefined) return { ...row, [name]: value }
  return Object.fromEntries(Object.entries(row).filter(([k]) => k !== name))
}

export function inferred (row: Row): Field[] {
  return Object.entries(row).map(([name, v]) => ({ name, type: typeOf(v), optional: true }))
}

export function readName (name: string): string {
  const words = name.replace(/^params\./, '').replace(/([a-z])([A-Z])/g, '$1 $2').replaceAll('_', ' ').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export interface Texts { t: (key: string) => string; te: (key: string) => boolean }

export function labelIn ({ t, te }: Texts, name: string, owner?: string): string {
  const key = [`owners.${owner}.${name}`, `fields.${name}`].find((k) => te(k))
  return key ? t(key) : readName(name)
}
