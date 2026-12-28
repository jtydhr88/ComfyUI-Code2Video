import type { Row } from './fields'

interface Values { json?: boolean; keyword?: string }
interface Keyed { keys: string[] }

export type Codec =
  | { kind: 'numbers' } & Values
  | { kind: 'words' } & Values
  | { kind: 'lines'; colon?: boolean; tail?: string } & Keyed
  | { kind: 'pairs' } & Keyed
  | { kind: 'objects' }
  | { kind: 'named' }
  | { kind: 'dict' }

const NUM = '-?\\d+(?:\\.\\d+)?(?:[eE][-+]?\\d+)?'
const COMMA = /,(?![^(]*\))/

export class RowsError extends Error {}

function json (text: string): unknown {
  try {
    return JSON.parse(text)
  } catch (e) {
    throw new RowsError((e as Error).message)
  }
}

function listed (v: unknown, keys: string[]): Row[] {
  if (!Array.isArray(v)) throw new RowsError('[...]')
  return v.map((x) => (Array.isArray(x) ? Object.fromEntries(keys.slice(0, x.length).map((k, i) => [k, x[i]]))
    : typeof x === 'object' && x !== null ? x as Row : { [keys[0]]: x }))
}

function line (text: string, c: Extract<Codec, { kind: 'lines' }>): Row {
  const anchor = text.match(new RegExp(`^\\s*(${NUM})\\s*[:,]\\s*@(\\d+)\\s*$`))
  if (anchor) return { [c.keys[0]]: Number(anchor[1]), anchor: Number(anchor[2]) }
  const m = text.match(new RegExp(`^\\s*${NUM}(?:\\s*[:,\\s]\\s*${NUM}){${c.keys.length - 1}}`))
  if (!m) throw new RowsError(text.trim())
  const v = (m[0].match(new RegExp(NUM, 'g')) ?? []).map(Number)
  const rest = text.slice(m[0].length).replace(/^[\s,:]+/, '').trim()
  return { ...Object.fromEntries(c.keys.map((k, i) => [k, v[i]])), ...(c.tail && rest ? { [c.tail]: rest } : {}) }
}

export function readRows (text: string, c: Codec): Row[] {
  const t = text.trim()
  if (c.kind === 'numbers' || c.kind === 'words') {
    if (!t || t === c.keyword) return []
    const all = t.startsWith('[') ? json(t) as unknown[] : t.split(/[\n;]/).flatMap((s) => s.split(COMMA)).map((s) => s.trim()).filter(Boolean)
    if (c.kind === 'words') return all.map((value) => ({ value }))
    if (all.some((x) => typeof x === 'object')) return listed(all, ['t', 'x', 'y'])
    if (all.some((x) => !Number.isFinite(Number(x)))) throw new RowsError(t)
    return all.map((x) => ({ value: Number(x) }))
  }
  if (!t) return []
  if (c.kind === 'named' || c.kind === 'dict') {
    const v = json(t)
    if (typeof v !== 'object' || v === null || Array.isArray(v)) throw new RowsError('{"name": ...}')
    return Object.entries(v).map(([name, x]) => (c.kind === 'dict' ? { name, value: x } : { ...(x as Row), name }))
  }
  if (c.kind === 'objects') return listed(json(t), ['value'])
  if (c.kind === 'pairs' || t.startsWith('[')) return listed(json(t), [...c.keys, ...(c.kind === 'lines' && c.tail ? [c.tail] : [])])
  return t.split(/[\n;]/).filter((s) => s.trim() && !s.trim().startsWith('# ')).map((s) => line(s, c))
}

const packed = (v: unknown) => JSON.stringify(v)

export function writeRows (rows: Row[], c: Codec, like: string): string {
  const old = like.trim()
  if (c.kind === 'numbers' || c.kind === 'words') {
    if (!rows.length) return c.keyword ?? (c.json ? '[]' : '')
    if (rows.some((r) => !('value' in r))) return packed(rows.map((r) => ('value' in r ? { t: r.value } : r)))
    const v = rows.map((r) => r.value)
    return old ? old.startsWith('[') ? packed(v) : v.join(', ') : c.json ? packed(v) : v.join(', ')
  }
  if (c.kind === 'named') return rows.length ? packed(Object.fromEntries(rows.map(({ name, ...r }) => [name, r]))) : '{}'
  if (c.kind === 'dict') return packed(Object.fromEntries(rows.map((r) => [r.name, r.value])))
  if (!rows.length) return old.startsWith('[') && c.kind === 'pairs' ? '[]' : ''
  if (c.kind === 'objects') return packed(rows)
  const keys = [...c.keys, ...(c.kind === 'lines' && c.tail ? [c.tail] : [])]
  const plain = rows.every((r) => Object.keys(r).every((k) => keys.includes(k) || k === 'anchor'))
  if (c.kind === 'pairs' || old.startsWith('[') || !plain) {
    const objects = !plain || /^\[\s*\{/.test(old)
    return packed(objects ? rows : rows.map((r) => keys.filter((k) => r[k] !== undefined).map((k) => r[k])))
  }
  return rows.map((r) => {
    const [first, ...rest] = c.keys
    if (r.anchor !== undefined) return `${r[first]}: @${r.anchor}`
    const tail = [...rest.map((k) => r[k]), ...(c.tail && r[c.tail] ? [r[c.tail]] : [])].join(', ')
    return `${r[first]}${c.colon ? ':' : ','} ${tail}`
  }).join('\n')
}

export function moved<T> (list: T[], from: number, to: number): T[] {
  const out = [...list]
  out.splice(to, 0, ...out.splice(from, 1))
  return out
}
