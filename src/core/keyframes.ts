import { type Easing, easingFn, fmtNum, formatEasing, isHold, looksLikeEasing, parseEasing } from './easing'
import { lerpValue } from './values'

export type KeyValue = number | string | boolean | null | KeyValue[] | { [k: string]: KeyValue }
export interface Key {
  t: number
  value: KeyValue
  easing?: Easing
}

export class KeyframeSyntaxError extends Error {}

const EASE_TAIL = /\s+((?:cubic-)?bezier\(\s*[^)]*\)|steps\([^)]*\)|spring\([^)]*\)|[A-Za-z]+)\s*$/
const TIME = /^\s*(-?\d+(?:\.\d*)?|-?\.\d+)\s*s?\s*$/
const BARE = /^[\p{L}\p{N}_#().,%\s-]+$/u

export function parseKeyValue(src: string): KeyValue {
  const s = src.trim()
  if (!s) throw new KeyframeSyntaxError('missing value')
  try {
    return JSON.parse(s) as KeyValue
  } catch {}
  if (BARE.test(s)) return s
  throw new KeyframeSyntaxError(`cannot read value '${s}'`)
}

function fromJson(data: unknown): Key[] {
  if (data && typeof data === 'object' && !Array.isArray(data) && (data as { kind?: unknown }).kind === 'keyframes') {
    data = ((data as { params?: { keys?: unknown } }).params || {}).keys
  }
  if (!Array.isArray(data)) throw new KeyframeSyntaxError('expected a list of keys')
  return data.map((k) => {
    if (k && typeof k === 'object' && !Array.isArray(k)) {
      const o = k as { t: unknown; value: KeyValue; easing?: Easing | null }
      if (!('t' in o) || !('value' in o)) throw new KeyframeSyntaxError(`bad key ${JSON.stringify(k)}`)
      const key: Key = { t: Number(o.t), value: o.value }
      if (o.easing != null) key.easing = o.easing
      return key
    }
    if (Array.isArray(k) && (k.length === 2 || k.length === 3)) {
      const key: Key = { t: Number(k[0]), value: k[1] as KeyValue }
      if (k.length === 3 && k[2] != null) key.easing = k[2] as Easing
      return key
    }
    throw new KeyframeSyntaxError(`bad key ${JSON.stringify(k)}`)
  })
}

function stripComment(line: string): string {
  if (line.trimStart().startsWith('#') && !/^\s*#[0-9a-fA-F]{3,8}\b/.test(line)) return ''
  return line.split(/\s#\s/)[0]
}

export function parseKeys(text: string, defaultEasing?: Easing | null): Key[] {
  const src = text.trim()
  if (src && '[{'.includes(src[0])) {
    let data: unknown, ok = true
    try { data = JSON.parse(src) } catch { ok = false }
    if (ok) return finish(fromJson(data), defaultEasing)
  }
  const keys: Key[] = []
  const parts = src.split(/\r\n|\r|\n/).flatMap((line) => stripComment(line).split(';'))
  parts.forEach((part, i) => {
    const n = i + 1
    if (!part.trim()) return
    const colon = part.indexOf(':')
    if (colon < 0) throw new KeyframeSyntaxError(`key ${n}: expected 'time: value', got '${part.trim()}'`)
    const tS = part.slice(0, colon)
    let rest = part.slice(colon + 1)
    const tm = tS.match(TIME)
    if (!tm) throw new KeyframeSyntaxError(`key ${n}: bad time '${tS.trim()}'`)
    let ease: Easing | undefined
    const m = rest.match(EASE_TAIL)
    if (m && m.index !== undefined && looksLikeEasing(m[1])) {
      const head = rest.slice(0, m.index)
      if (head.trim()) {
        try { ease = parseEasing(m[1]) } catch (e) { throw new KeyframeSyntaxError((e as Error).message) }
        rest = head
      }
    }
    let value: KeyValue
    try { value = parseKeyValue(rest) } catch (e) { throw new KeyframeSyntaxError(`key ${n}: ${(e as Error).message}`) }
    const key: Key = { t: parseFloat(tm[1]), value }
    if (ease !== undefined) key.easing = ease
    keys.push(key)
  })
  return finish(keys, defaultEasing)
}

function finish(keys: Key[], defaultEasing?: Easing | null): Key[] {
  if (!keys.length) throw new KeyframeSyntaxError('no keys')
  for (let i = 1; i < keys.length; i++) {
    if (keys[i].t < keys[i - 1].t) throw new KeyframeSyntaxError(`key times must not decrease: ${keys[i - 1].t} then ${keys[i].t}`)
  }
  if (defaultEasing != null) for (const k of keys.slice(0, -1)) if (k.easing === undefined) k.easing = defaultEasing
  return keys
}

export function jsonText(v: unknown): string {
  if (typeof v === 'number') return Number.isFinite(v) ? fmtNum(v) : 'null'
  if (Array.isArray(v)) return `[${v.map(jsonText).join(', ')}]`
  if (v && typeof v === 'object') return `{${Object.entries(v).map(([k, x]) => `${JSON.stringify(k)}: ${jsonText(x)}`).join(', ')}}`
  return JSON.stringify(v)
}

const BARE_OUT = /^(#[0-9a-fA-F]{3,8}|[A-Za-z][\w-]*)$/

function textable(k: Key): boolean {
  return k.easing === undefined || formatEasing(k.easing) !== null
}

export function formatKeys(keys: Key[]): string {
  if (!keys.every(textable)) {
    return '[' + keys.map((k) => jsonText(k.easing === undefined ? { t: k.t, value: k.value } : k)).join(',\n ') + ']'
  }
  return keys.map((k) => {
    const v = k.value
    const vs = typeof v === 'string' && BARE_OUT.test(v) && !reserved(v) ? v : jsonText(v)
    const es = k.easing === undefined ? '' : ' ' + formatEasing(k.easing)
    return `${fmtNum(k.t)}: ${vs}${es}`
  }).join('\n')
}

function reserved(v: string): boolean {
  return ['true', 'false', 'null', 'NaN', 'Infinity'].includes(v)
}

export function tryParseKeys(text: string): { keys: Key[] | null; error: string | null } {
  try {
    return { keys: parseKeys(text), error: null }
  } catch (e) {
    return { keys: null, error: (e as Error).message }
  }
}

export function valueAt(keys: Key[], t: number, defaultEasing?: Easing | null): KeyValue {
  if (!keys.length) return null
  if (t <= keys[0].t) return keys[0].value
  const last = keys[keys.length - 1]
  if (t >= last.t) return last.value
  let i = 0
  while (i < keys.length - 1 && keys[i + 1].t <= t) i++
  const a = keys[i], b = keys[i + 1]
  const ease = a.easing ?? defaultEasing ?? null
  if (isHold(ease)) return a.value
  const span = b.t - a.t
  const k = span <= 0 ? 1 : easingFn(ease)((t - a.t) / span)
  return lerpValue(a.value, b.value, k)
}

export function sortKeys(keys: Key[]): Key[] {
  return keys.map((k, i) => ({ k, i })).sort((a, b) => a.k.t - b.k.t || a.i - b.i).map((x) => x.k)
}
