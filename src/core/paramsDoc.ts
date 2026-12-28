import type { Field, FieldType } from './fields'

const list = (v: unknown) => (Array.isArray(v) && v.length ? v.map((x) => (typeof x === 'number' ? x : String(x))) : undefined)
const num = (v: unknown) => (typeof v === 'number' ? v : undefined)

export function parseParams (text: string, language = 'en'): { params: Field[]; error: string } {
  const said = (d: Record<string, unknown>, one: string, all: string) => String((d[all] as Record<string, string> | undefined)?.[language] || d[one] || '')
  let doc: unknown
  try {
    doc = JSON.parse(text.trim() || '{}')
  } catch (e) {
    return { params: [], error: (e as Error).message }
  }
  if (typeof doc !== 'object' || doc === null || Array.isArray(doc)) return { params: [], error: '{"name": {"type": ..., "default": ...}}' }
  return {
    error: '',
    params: Object.entries(doc as Record<string, Record<string, unknown> | null>).filter(([, d]) => typeof d === 'object' && d !== null).map(([name, d]) => {
      const options = list(d!.options)
      return {
        name, type: (options && d!.type !== 'number' && d!.type !== 'int' ? 'enum' : d!.type ?? 'string') as FieldType, options,
        label: said(d!, 'label', 'labels') || name, tip: said(d!, 'doc', 'docs'),
        default: d!.default, min: num(d!.min), max: num(d!.max), step: num(d!.step),
      }
    }),
  }
}

export function withDefault (text: string, name: string, value: unknown): string {
  const doc = JSON.parse(text) as Record<string, Record<string, unknown>>
  doc[name] = { ...doc[name], default: value }
  return JSON.stringify(doc, null, 1)
}
