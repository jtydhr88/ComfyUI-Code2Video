import { formatKeys, type Key, parseKeys } from './keyframes'

export interface KeyNote { before: string[]; after: string }
export interface KeyDoc { keys: Key[]; notes: WeakMap<Key, KeyNote>; tail: string[] }

const FULL_COMMENT = (line: string) => line.trimStart().startsWith('#') && !/^\s*#[0-9a-fA-F]{3,8}\b/.test(line)

export function readKeyDoc (text: string): KeyDoc {
  const keys = parseKeys(text)
  const notes = new WeakMap<Key, KeyNote>()
  const src = text.trim()
  if (!src || '[{'.includes(src[0])) return { keys, notes, tail: [] }
  let pending: string[] = []
  let k = 0
  for (const line of text.split(/\r\n|\r|\n/)) {
    if (FULL_COMMENT(line)) { pending.push(line.trim()); continue }
    const [body, ...rest] = line.split(/\s#\s/)
    const count = body.split(';').filter((p) => p.trim()).length
    if (!count) {
      if (pending.length || k) pending.push('')
      continue
    }
    const first = keys[k]
    const last = keys[k + count - 1]
    if (first) notes.set(first, { before: pending, after: '' })
    if (last && rest.length) {
      const n = notes.get(last) ?? { before: [], after: '' }
      notes.set(last, { ...n, after: rest.join(' # ').trim() })
    }
    pending = []
    k += count
  }
  while (pending.length && pending[pending.length - 1] === '') pending.pop()
  return { keys, notes, tail: pending }
}

export function writeKeyDoc ({ keys, notes, tail }: KeyDoc): string {
  const plain = formatKeys(keys)
  if (plain.startsWith('[')) return plain
  const lines = plain.split('\n')
  const out: string[] = []
  keys.forEach((k, i) => {
    const n = notes.get(k)
    if (n) out.push(...n.before)
    out.push(n?.after ? `${lines[i]} # ${n.after}` : lines[i])
  })
  out.push(...tail)
  return out.join('\n')
}

export function dropKeyNotes (doc: KeyDoc, removed: Key[]): void {
  const gone = new Set(removed)
  let carry: string[] = []
  for (const k of [...doc.keys]) {
    const n = doc.notes.get(k)
    if (gone.has(k)) { carry = [...carry, ...(n?.before ?? [])]; continue }
    if (carry.length) {
      doc.notes.set(k, { before: [...carry, ...(n?.before ?? [])], after: n?.after ?? '' })
      carry = []
    }
  }
  doc.tail = [...carry, ...doc.tail]
}
