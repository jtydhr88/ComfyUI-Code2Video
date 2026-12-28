import { type Field, firstValue, type Row } from './fields'

const TIMES = ['t', 'at', 'value']

export function newRow (rows: Row[], fields: Field[], named: boolean): Row {
  const last = rows.at(-1)
  const row: Row = last ? structuredClone(last) : Object.fromEntries(fields.filter((f) => !f.optional).map((f) => [f.name, firstValue(f)]))
  const at = TIMES.find((k) => typeof row[k] === 'number' && fields.some((f) => f.name === k && f.unit === 's'))
  if (last && at) row[at] = +((row[at] as number) + 1).toFixed(3)
  if (named) {
    const base = String(row.name || 'item').replace(/\d+$/, '')
    let k = 1
    while (rows.some((r) => r.name === `${base}${k}`)) k++
    row.name = last ? `${base}${k}` : row.name || `${base}${k}`
  }
  return row
}
