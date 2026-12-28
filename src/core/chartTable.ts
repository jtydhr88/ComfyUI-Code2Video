import { type Row } from './fields'
import { moved, RowsError } from './rows'

type Kind = 'csv' | 'lists' | 'flat' | 'map' | 'records' | 'series'

export interface Table {
  kind: Kind
  corner: string
  names: (string | undefined)[]
  labels: unknown[] | null
  cells: unknown[][]
  long: boolean
  delimiter: string
  doc?: Row
  own?: Row[]
}

const LABEL_KEYS = ['label', 'name', 'category', 'x', 'period', 'date', 'year', 'time']
const NUMBER = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i

export function numberIn (v: unknown): number | null {
  if (typeof v === 'number') return v
  if (typeof v !== 'string') return null
  let s = v.replace(/[\s_]/g, '')
  if (s.includes(',') && s.split('.').length <= 2 && s.split('.')[0].split(',').slice(1).every((p) => p.length === 3)) s = s.replaceAll(',', '')
  s = s.replace(/%+$/, '')
  return NUMBER.test(s) ? Number(s) : null
}

export const shown = (v: unknown): string => (v === null || v === undefined ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v))
const blank = (v: unknown) => shown(v).trim() === ''
const count = (text: string, c: string) => text.split(c).length - 1
const isRecord = (v: unknown): v is Row => typeof v === 'object' && v !== null && !Array.isArray(v)

function delimiterOf (text: string): string {
  const sample = text.slice(0, 4096)
  return sample.includes('\t') ? '\t' : count(sample, ';') > count(sample, ',') ? ';' : ','
}

function splitCsv (text: string): string[][] {
  const delimiter = delimiterOf(text)
  const rows: string[][] = [[]]
  let cell = '', quoted = false, start = true
  const end = () => { rows.at(-1)!.push(cell.trim()); cell = ''; start = true }
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (quoted) {
      if (c !== '"') cell += c
      else if (text[i + 1] === '"') cell += text[++i]
      else quoted = false
    } else if (c === '"' && start) {
      quoted = true
      start = false
    } else if (c === delimiter) end()
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++
      end()
      rows.push([])
    } else {
      cell += c
      start = false
    }
  }
  end()
  return rows.filter((r) => r.some((x) => x !== ''))
}

function fromRows (kind: Kind, header: string[] | null, body: unknown[][], delimiter = ','): Table {
  const width = Math.max(header?.length ?? 0, ...body.map((r) => r.length), 1)
  const auto = width === 1 || !header && body.every((r) => numberIn(r[0]) !== null)
  const from = auto ? 0 : 1
  return {
    kind, delimiter,
    long: width === 3 && !!header && body.some((r) => !blank(r[1]) && numberIn(r[1]) === null),
    corner: auto ? '' : header?.[0] ?? '',
    names: Array.from({ length: width - from }, (_, i) => (header ? header[i + from] ?? '' : undefined)),
    labels: auto ? null : body.map((r) => r[0] ?? ''),
    cells: body.map((r) => Array.from({ length: width - from }, (_, i) => r[i + from] ?? (kind === 'csv' ? '' : null))),
  }
}

function fromCells (rows: string[][], delimiter?: string): Table {
  const header = rows[0].some((c) => numberIn(c) === null) ? rows[0] : null
  return fromRows('csv', header, header ? rows.slice(1) : rows, delimiter)
}

const ordered = (text: string): unknown => JSON.parse(text.replace(/"(?:[^"\\]|\\.)*"(\s*:)?/g, (s, colon) => (colon ? `"_${s.slice(1)}` : s)))
const entries = (o: Row): [string, unknown][] => Object.entries(o).map(([k, v]) => [k.slice(1), v])
const object = (all: [string, unknown][]) => `{${all.filter(([, v]) => v !== undefined).map(([k, v]) => `${JSON.stringify(k)}:${JSON.stringify(v)}`).join(',')}}`

function fromSeries (doc: Row): Table {
  const list = doc.series as unknown[]
  const own = (isRecord(list[0]) ? list : [{ values: list }]) as Row[]
  if (!own.every((s) => isRecord(s) && Array.isArray(s.values ?? []))) throw new RowsError('{"labels": [...], "series": [{"name": ..., "values": [...]}]}')
  const labels = Array.isArray(doc.labels) && doc.labels.length ? doc.labels : null
  const values = own.map((s) => (s.values ?? []) as unknown[])
  const rows = Array.from({ length: Math.max(labels?.length ?? 0, ...values.map((v) => v.length)) })
  return {
    kind: 'series', corner: '', long: false, delimiter: ',', doc, own,
    names: own.map((s) => (s.name === undefined ? undefined : String(s.name))),
    labels: labels && rows.map((_, i) => labels[i] ?? ''),
    cells: rows.map((_, r) => values.map((v) => v[r] ?? null)),
  }
}

function fromRecords (list: Row[]): Table {
  const rows = list.map((r) => new Map(entries(r)))
  const keys = [...new Set(rows.flatMap((r) => [...r.keys()]))]
  const label = keys.find((k) => LABEL_KEYS.includes(k.toLowerCase())) ?? keys.find((k) => rows.some((r) => numberIn(r.get(k)) === null))
  const names = keys.filter((k) => k !== label)
  return {
    kind: 'records', corner: label ?? '', names, long: false, delimiter: ',',
    labels: label ? rows.map((r) => r.get(label)) : null,
    cells: rows.map((r) => names.map((k) => r.get(k))),
  }
}

export function readTable (text: string): Table {
  const s = text.trim()
  if (!s) return { kind: 'csv', corner: 'label', names: ['value'], labels: [], cells: [], long: false, delimiter: ',' }
  if (!/^[[{]/.test(s)) return fromCells(splitCsv(s), delimiterOf(s))
  let doc: unknown
  try {
    doc = JSON.parse(s)
  } catch (e) {
    throw new RowsError((e as Error).message)
  }
  if (isRecord(doc) && 'series' in doc) {
    if (!Array.isArray(doc.series) || !doc.series.length) throw new RowsError('{"series": [...]}')
    return fromSeries(doc)
  }
  if (isRecord(doc)) {
    const all = entries(ordered(s) as Row)
    return { kind: 'map', corner: '', names: [undefined], labels: all.map(([k]) => k), cells: all.map(([, v]) => [v]), long: false, delimiter: ',' }
  }
  const list = doc as unknown[]
  if (!list.length) throw new RowsError('[]')
  if (list.every(isRecord)) return fromRecords(ordered(s) as Row[])
  if (!list.every(Array.isArray)) return fromRows('flat', null, list.map((x) => [x]))
  const lists = list as unknown[][]
  const header = lists[0].every((c) => typeof c === 'string') && lists[0].some((c) => numberIn(c) === null)
  return fromRows('lists', header ? lists[0] as string[] : null, header ? lists.slice(1) : lists)
}

export const nameOf = (t: Table, c: number): string => t.names[c] ?? (t.kind === 'map' && !c ? 'value' : `series ${c + 1}`)
export const labelOf = (t: Table, r: number): string => (t.labels ? shown(t.labels[r]) : String(r + 1))
const numbered = (t: Table) => t.cells.map((_, i) => String(i + 1))

function rowsOf (t: Table, full: boolean): unknown[][] {
  const titled = full || t.corner !== '' || t.names.some((n) => n !== undefined)
  const corner = full && numberIn(t.corner || '0') !== null ? 'label' : t.corner
  const names = t.names.map((_, i) => nameOf(t, i))
  const labels = t.labels ?? (full ? numbered(t) : null)
  return [...(titled ? [labels ? [corner, ...names] : names] : []), ...t.cells.map((r, i) => (labels ? [labels[i], ...r] : r))]
}

function csv (t: Table, full: boolean): string {
  const quote = (v: string) => (/["\n\r]/.test(v) || v.includes(t.delimiter) ? `"${v.replaceAll('"', '""')}"` : v)
  return rowsOf(t, full).map((r) => r.map((v) => quote(shown(v))).join(t.delimiter)).join('\n')
}

function series (t: Table): string {
  const values = (c: number) => t.cells.map((r) => r[c] ?? null)
  const doc = { ...t.doc, ...(t.labels ? { labels: t.labels } : t.kind === 'series' ? {} : { labels: numbered(t) }) }
  const flat = t.doc && !isRecord((t.doc.series as unknown[])[0]) && t.names.length === 1 && t.names[0] === undefined
  return JSON.stringify({
    ...doc,
    series: flat ? values(0) : t.names.map((n, c) => ({ ...t.own?.[c], ...(n === undefined && t.kind === 'series' ? {} : { name: nameOf(t, c) }), values: values(c) })),
  })
}

const WRITERS: Record<Kind, ((t: Table) => string)[]> = {
  csv: [(t) => csv(t, false), (t) => csv(t, true), series],
  lists: [(t) => JSON.stringify(rowsOf(t, false)), (t) => JSON.stringify(rowsOf(t, true)), series],
  flat: [(t) => JSON.stringify(t.cells.map((r) => r[0])), series],
  map: [(t) => object((t.labels ?? []).map((k, i) => [shown(k), t.cells[i][0] ?? null])), series],
  records: [(t) => `[${t.cells.map((r, i) => object([...(t.labels ? [[t.corner || 'label', t.labels[i]] as [string, unknown]] : []), ...r.map((v, c): [string, unknown] => [nameOf(t, c), v])])).join(',')}]`, series],
  series: [series],
}

function says (text: string, b: Table): boolean {
  let a: Table
  try {
    a = readTable(text)
  } catch {
    return false
  }
  return a.long === b.long && a.names.length === b.names.length && a.cells.length === b.cells.length
    && a.names.every((_, c) => nameOf(a, c) === nameOf(b, c))
    && a.cells.every((r, i) => labelOf(a, i) === labelOf(b, i) && r.every((v, c) => (isText(a, c) ? shown(v) === shown(b.cells[i][c]) : numberIn(v) === numberIn(b.cells[i][c]))))
}

const emptyRow = (t: Table, r: number) => (!t.labels || blank(t.labels[r])) && t.cells[r].every(blank)

function filled (t: Table): Table {
  let last = t.cells.length
  while (last && emptyRow(t, last - 1)) last--
  const keep = t.cells.map((_, i) => i < last && (t.kind !== 'csv' || !emptyRow(t, i)))
  return { ...t, labels: t.labels && t.labels.filter((_, i) => keep[i]), cells: t.cells.filter((_, i) => keep[i]) }
}

export function writeTable (table: Table): string {
  const t = filled(table)
  const tries = WRITERS[t.kind].map((write) => write(t))
  if (t.long || !t.cells.length) return tries[0]
  return tries.find((text) => says(text, t)) ?? tries.at(-1)!
}

export const hasCorner = (t: Table) => !!t.labels && ['csv', 'lists', 'records'].includes(t.kind)
export const isText = (t: Table, c: number) => t.long && c === 0
export const misread = (t: Table, r: number, c: number) => !isText(t, c) && !blank(t.cells[r][c]) && numberIn(t.cells[r][c]) === null
const nothing = (t: Table) => (t.kind === 'csv' ? '' : null)

function typed (t: Table, text: string, as: 'label' | 'number' | 'text'): unknown {
  const s = text.trim()
  if (t.kind === 'csv' || as === 'text') return s
  const n = numberIn(s)
  if (as === 'label') return n !== null && t.labels?.some((x) => typeof x === 'number') ? n : s
  return s === '' ? null : n ?? s
}

export function setCell (t: Table, r: number, c: number, text: string): Table {
  if (r < 0) return c < 0 ? { ...t, corner: text.trim() } : { ...t, names: t.names.map((n, i) => (i === c ? text.trim() : n)) }
  if (c < 0) {
    const label = typed(t, text, 'label')
    return { ...t, labels: (t.labels ?? numbered(t)).map((x, i) => (i === r ? label : x)) }
  }
  const v = typed(t, text, isText(t, c) ? 'text' : 'number')
  return { ...t, cells: t.cells.map((row, i) => (i === r ? row.map((x, j) => (j === c ? v : x)) : row)) }
}

const eachColumns = (t: Table, change: <T>(all: T[]) => T[]): Table => ({ ...t, names: change(t.names), own: t.own && change(t.own), cells: t.cells.map((r) => change(r)) })
const eachRows = (t: Table, change: <T>(all: T[]) => T[]): Table => ({ ...t, labels: t.labels && change(t.labels), cells: change(t.cells) })

export const addRow = (t: Table): Table => ({ ...t, labels: t.labels && [...t.labels, ''], cells: [...t.cells, t.names.map(() => nothing(t))] })
export const removeRow = (t: Table, r: number) => eachRows(t, (all) => all.filter((_, i) => i !== r))
export const moveRow = (t: Table, r: number, to: number) => eachRows(t, (all) => moved(all, r, to))
export const removeColumn = (t: Table, c: number) => eachColumns(t, (all) => all.filter((_, i) => i !== c))
export const moveColumn = (t: Table, c: number, to: number) => eachColumns({ ...t, names: t.names.map((_, i) => nameOf(t, i)) }, (all) => moved(all, c, to))

export function addColumn (t: Table): Table {
  const names = t.names.map((_, i) => nameOf(t, i))
  let n = names.length + 1
  while (names.includes(`series ${n}`)) n++
  return { ...t, names: [...names, `series ${n}`], own: t.own && [...t.own, {}], cells: t.cells.map((r) => [...r, nothing(t)]) }
}

export function pastedRows (text: string): string[][] | null {
  const s = text.replace(/[\r\n]+$/, '')
  if (!s.trim()) return null
  if (/[\t\n\r]/.test(s)) return splitCsv(s)
  if (!/[,;]/.test(s) || numberIn(s) !== null) return null
  const rows = splitCsv(s)
  return rows[0]?.slice(1).some((c) => numberIn(c) !== null) ? rows : null
}

const headed = (rows: string[][]) => rows[0].every((c) => numberIn(c) === null) && rows.slice(1).some((r) => r.some((c) => numberIn(c) !== null))

function replaced (t: Table, rows: string[][]): Table {
  const p = fromCells(rows)
  const next: Table = { ...p, kind: p.long ? 'csv' : t.kind, delimiter: t.delimiter }
  if (next.kind === 'series') Object.assign(next, { doc: { ...t.doc, labels: undefined }, own: p.names.map((_, i) => ({ ...t.own?.[i], name: undefined })) })
  return { ...next, cells: p.cells.map((r) => r.map((v, c) => typed(next, shown(v), isText(p, c) ? 'text' : 'number'))) }
}

export function pasteInto (t: Table, r: number, c: number, rows: string[][]): Table {
  if (c < 0 && (r < 0 || !r && headed(rows))) return replaced(t, rows)
  let next = t
  while (!t.long && next.names.length < c + Math.max(...rows.map((x) => x.length))) next = addColumn(next)
  while (next.cells.length < r + rows.length) next = addRow(next)
  rows.forEach((row, i) => row.forEach((v, j) => { if (c + j < next.names.length) next = setCell(next, r + i, c + j, v) }))
  return next
}
