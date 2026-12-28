import type { ApiPrompt } from './types'

export type Ids = Record<string, string>
export interface Named { id: string; known?: string }

export const scopeOf = (id: string) => id.slice(0, Math.max(0, id.lastIndexOf(':')))
export const lastOf = (id: string) => id.slice(id.lastIndexOf(':') + 1)

const order = new Intl.Collator('en', { numeric: true })
export const byNumber = (a: string, b: string) => order.compare(lastOf(a), lastOf(b)) || order.compare(a, b)

export function filmIds (nodes: Named[]): Ids {
  const ids: Ids = {}
  const taken = new Set<string>()
  const seen = new Set<string>()
  const left: [string, string][] = []
  for (const { id, known } of [...nodes].sort((a, b) => byNumber(a.id, b.id))) {
    const own = lastOf(id), twin = seen.has(own)
    seen.add(own)
    if (!twin && known && !taken.has(known)) {
      ids[id] = known
      taken.add(known)
    } else left.push([id, twin ? id.replaceAll(':', '_') : own])
  }
  for (const [id, own] of left) {
    let name = own
    while (taken.has(name)) name += '_'
    ids[id] = name
    taken.add(name)
  }
  return ids
}

export function partNames (titles: string[]): string[] {
  const out: string[] = []
  for (const title of titles) {
    const name = title.replaceAll('/', '-').trim() || 'Subgraph'
    let k = 1
    while (out.includes(k === 1 ? name : `${name} ${k}`)) k++
    out.push(k === 1 ? name : `${name} ${k}`)
  }
  return out
}

export function socketName (filmId: string, slot: number, output: string): string {
  return slot || /^\d+$/.test(filmId) ? `${output.toLowerCase()} ${filmId}` : filmId
}

export function renamed (prompt: ApiPrompt, ids: Ids): ApiPrompt {
  return Object.fromEntries(Object.entries(prompt).map(([id, n]) => [ids[id], {
    ...n,
    inputs: Object.fromEntries(Object.entries(n.inputs).map(([k, v]) =>
      [k, Array.isArray(v) && v.length === 2 && String(v[0]) in ids ? [ids[String(v[0])], v[1]] : v])),
  }]))
}

export function canvasId (filmId: string, ids: Ids): string | undefined {
  return Object.keys(ids).find((c) => ids[c] === filmId)
}
