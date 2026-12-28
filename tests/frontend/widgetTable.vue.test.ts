import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { addColumn, addRow, moveColumn, moveRow, nameOf, pastedRows, pasteInto, readTable, removeColumn, removeRow, setCell, type Table, writeTable } from '../../src/core/chartTable'
import WidgetTable from '../../src/vue/fields/WidgetTable.vue'
import { fakeHost, mountWidget } from './widgetHost'

const CSV = 'quarter,2025,2026\nQ1,120,150\nQ2,180,210'
const edit = (text: string, change: (t: Table) => Table) => writeTable(change(readTable(text)))

describe('chart data as a table', () => {
  it.each([
    ['name;value\nx;1 234\ny;5', 'name;value\nx;1 234\ny;7'],
    ['a\tb\nx\t1.50\n"p ""q"", r"\t5', 'a\tb\nx\t1.50\np "q", r\t7'.replace('p "q", r', '"p ""q"", r"')],
    ['value\n3\n5', 'value\n3\n7'],
    ['3\n5', '3\n7'],
    ['1,2\n3,5', '1,2\n7,5'],
    ['{"2021": 62, "2020": 38}', '{"2021":62,"2020":7}'],
    ['[{"label": "a", "2025": 3}, {"label": "b", "2025": 4, "1999": 1}]', '[{"label":"a","2025":3},{"label":"b","2025":7,"1999":1}]'],
    ['[["k", "v"], ["a", 3], ["b", 4]]', '[["k","v"],["a",3],["b",7]]'],
    ['[["a", 3], ["b", 4]]', '[["a",3],["b",7]]'],
    ['[1, 2, 3]', '[1,7,3]'],
    ['{"labels": [2020, 2021], "series": [3, 4]}', '{"labels":[2020,2021],"series":[3,7]}'],
    ['{"labels": ["a", "b"], "series": [{"name": "S", "values": [1, 2], "color": "#f00"}]}', '{"labels":["a","b"],"series":[{"name":"S","values":[1,7],"color":"#f00"}]}'],
  ])('keeps the format of %s', (text, edited) => {
    expect(edit(text, (t) => setCell(t, 1, 0, '7'))).toBe(edited)
  })

  it('adds, removes and moves rows and columns', () => {
    expect(edit(CSV, (t) => setCell(setCell(addRow(t), 2, -1, 'Q3'), 2, 1, '9'))).toBe(`${CSV}\nQ3,,9`)
    expect(edit(CSV, (t) => removeRow(t, 0))).toBe('quarter,2025,2026\nQ2,180,210')
    expect(edit(CSV, (t) => moveRow(t, 0, 1))).toBe('quarter,2025,2026\nQ2,180,210\nQ1,120,150')
    expect(edit(CSV, (t) => moveColumn(t, 0, 1))).toBe('quarter,2026,2025\nQ1,150,120\nQ2,210,180')
    expect(edit(CSV, (t) => removeColumn(t, 0))).toBe('quarter,2026\nQ1,150\nQ2,210')
    expect(edit(CSV, (t) => setCell(addColumn(t), 0, 2, '1'))).toBe('quarter,2025,2026,series 3\nQ1,120,150,1\nQ2,180,210,')
    expect(edit(CSV, addRow)).toBe(CSV)
  })

  it('a series keeps its colour when it moves', () => {
    const text = '{"labels":["a"],"series":[{"name":"S","values":[1],"color":"#f00"},{"name":"T","values":[2]}]}'
    expect(JSON.parse(edit(text, (t) => moveColumn(t, 0, 1))).series).toEqual([{ name: 'T', values: [2] }, { name: 'S', values: [1], color: '#f00' }])
  })

  it('names what a format has no place for', () => {
    expect(edit('3\n5', (t) => setCell(t, 0, -1, 'A'))).toBe('label,series 1\nA,3\n2,5')
    expect(edit('A,3', (t) => t)).toBe('A,3')
    expect(JSON.parse(edit('{"a": 1, "b": 2}', (t) => setCell(addColumn(t), 0, 1, '4')))).toEqual({ labels: ['a', 'b'], series: [{ name: 'value', values: [1, 2] }, { name: 'series 2', values: [4, null] }] })
    expect(JSON.parse(edit('{"a": 1, "b": 2}', (t) => setCell(t, 0, -1, 'series')))).toEqual({ labels: ['series', 'b'], series: [{ name: 'value', values: [1, 2] }] })
  })

  it('knows a period, name, value list', () => {
    const t = readTable('period,name,value\n2020,x,1\n2021,y,2')
    expect([t.long, t.labels, t.cells]).toEqual([true, ['2020', '2021'], [['x', '1'], ['y', '2']]])
    expect(writeTable(setCell(t, 0, 0, 'z'))).toBe('period,name,value\n2020,z,1\n2021,y,2')
    expect(readTable('q,a,b\nx,1,\ny,,2').long).toBe(false)
  })

  it('reads what a spreadsheet puts on the clipboard', () => {
    expect(pastedRows('North\t1,200\nSouth\t"a ""b"""\n')).toEqual([['North', '1,200'], ['South', 'a "b"']])
    expect(pastedRows('A,3')).toEqual([['A', '3']])
    expect(['1,200', 'Smith, John', 'word', '\n'].map(pastedRows)).toEqual([null, null, null, null])
  })

  it('pastes into the cells and grows, or replaces the table from its corner', () => {
    expect(edit(CSV, (t) => pasteInto(t, 1, 1, [['1', '2'], ['3', '4']]))).toBe('quarter,2025,2026,series 3\nQ1,120,150,\nQ2,180,1,2\n,,3,4')
    const whole = [['month', 'visits'], ['Jan', '1,200']]
    expect(edit(CSV, (t) => pasteInto(t, -1, -1, whole))).toBe('month,visits\nJan,"1,200"')
    expect(edit(CSV, (t) => pasteInto(t, 0, -1, whole))).toBe('month,visits\nJan,"1,200"')
    expect(edit('{"labels": ["a"], "series": [{"name": "S", "values": [1]}]}', (t) => pasteInto(t, -1, -1, whole))).toBe('{"labels":["Jan"],"series":[{"name":"visits","values":[1200]}]}')
    expect(nameOf(pasteInto(readTable('[1, 2]'), 0, 0, [['5'], ['6'], ['7']]), 0)).toBe('series 1')
  })
})

describe('WidgetTable', () => {
  const open = (text: string) => {
    const { host } = fakeHost({}, {}, 'C2V_ChartLayer', 'data')
    return { host, w: mountWidget(WidgetTable, text, host) }
  }
  const at = (w: ReturnType<typeof mountWidget>, cell: string) => w.get<HTMLInputElement>(`[data-cell="${cell}"]`)

  it('shows headings, names and values and writes nothing by itself', async () => {
    const { w, host } = open(CSV)
    expect(w.findAll<HTMLInputElement>('[data-cell]').map((c) => c.element.value)).toEqual(['quarter', '2025', '2026', 'Q1', '120', '150', 'Q2', '180', '210'])
    await at(w, '0,0').trigger('focus')
    await at(w, '0,0').trigger('blur')
    expect(w.props('modelValue')).toBe(CSV)
    expect(host.commit).not.toHaveBeenCalled()
    w.unmount()
  })

  it('keeps what is being typed and commits when it is left', async () => {
    const { w, host } = open('[1, 2]')
    await at(w, '0,0').setValue('2.')
    expect(at(w, '0,0').element.value).toBe('2.')
    await at(w, '0,0').setValue('2.5')
    expect(host.commit).not.toHaveBeenCalled()
    await at(w, '0,0').trigger('blur')
    expect(w.props('modelValue')).toBe('[2.5,2]')
    expect(host.commit).toHaveBeenCalledTimes(1)
    w.unmount()
  })

  it('Enter goes down and adds a row at the end', async () => {
    const { w } = open(CSV)
    await at(w, '1,0').trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(document.activeElement).toBe(at(w, '2,0').element)
    expect(w.props('modelValue')).toBe(CSV)
    await at(w, '2,0').setValue('5')
    expect(w.props('modelValue')).toBe(`${CSV}\n,5,`)
    w.unmount()
  })

  it('marks a value that is no number', async () => {
    const { w } = open(CSV)
    await at(w, '0,1').setValue('n/a')
    expect(at(w, '0,1').attributes('aria-invalid')).toBe('true')
    expect(at(w, '0,0').attributes('aria-invalid')).toBe('false')
    w.unmount()
  })

  it('a form field, a text it cannot read and a connected input are left alone', async () => {
    const field = open('{{ sales }}')
    expect(field.w.text()).toContain('sales')
    expect(field.w.find('[data-cell]').exists()).toBe(false)
    const broken = open('{"labels": [')
    expect(broken.w.find('[role=alert]').exists()).toBe(true)
    const linked = open(CSV)
    ;(linked.host.linked as { value: boolean }).value = true
    await nextTick()
    expect(at(linked.w, '0,0').element.readOnly).toBe(true)
    expect(linked.w.findAll<HTMLButtonElement>('[data-part=row-tools] button, [data-part=column-tools] button, [data-part=table-row], [data-part=table-column]').every((b) => b.element.disabled)).toBe(true)
    for (const { w } of [field, broken, linked]) w.unmount()
  })
})
