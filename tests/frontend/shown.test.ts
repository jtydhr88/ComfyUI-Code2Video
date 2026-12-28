import { describe, expect, it } from 'vitest'

import catalogue from '../../docs/agent/catalogue.json'
import effects from '../../web/runtime/effects.json'
import { hiddenInputs, SHOWN } from '../../src/nodes/shown'
import { giveWidgets, WIDGETS } from '../../src/nodes/widgets'

type Entry = { id: string; inputs: { name: string; key?: string; type: string; default?: unknown }[] }
const NODES = new Map((catalogue.nodes as unknown as Entry[]).map((n) => [n.id, n]))

function hidden (id: string, values: Record<string, unknown> = {}, linked: string[] = [], sources: Record<string, string> = {}) {
  const defaults = Object.fromEntries(NODES.get(id)!.inputs.map((i) => [i.name, i.default]))
  return hiddenInputs(id, { value: (n) => (n in values ? values[n] : defaults[n]), linked: (n) => linked.includes(n), source: (n) => sources[n] })
}

describe('the tables name real inputs', () => {
  it.each(Object.entries(SHOWN))('%s', (id, rules) => {
    const names = new Set(NODES.get(id)!.inputs.map((i) => i.name))
    expect(rules.flatMap(([n]) => n.split(' ')).filter((n) => !names.has(n))).toEqual([])
  })
  it.each(Object.entries(WIDGETS))('%s widgets', (id, specs) => {
    const texts = new Set(NODES.get(id)!.inputs.filter((i) => ['STRING', 'COMBO'].includes(i.type)).map((i) => i.name))
    expect(Object.keys(specs).filter((n) => !texts.has(n))).toEqual([])
  })
})

describe('inputs follow the choice', () => {
  it('a rectangle has no polygon, star or text inputs, a polygon has sides', () => {
    for (const n of ['sides', 'points', 'text', 'font', 'path']) expect(hidden('C2V_ShapeLayer')).toContain(n)
    expect(hidden('C2V_ShapeLayer', { shape: 'polygon' })).not.toContain('sides')
  })
  it('a clip has no sequence settings, a numbered sequence has', () => {
    expect(hidden('C2V_VideoLayer', { src: 'a.mp4' })).toContain('fps')
    expect(hidden('C2V_VideoLayer', { src: 'plates/f_%04d.png' })).not.toContain('fps')
  })
  it('a connected input is always shown, and a connected choice hides nothing', () => {
    expect(hidden('C2V_ShapeLayer', {}, ['sides'])).not.toContain('sides')
    expect(hidden('C2V_ShapeLayer', {}, ['shape'])).not.toContain('points')
  })
  it('the type of what is connected counts', () => {
    expect(hidden('C2V_RenderLayer', {}, ['source'], { source: 'C2V_COMPOSITION' })).toContain('fps')
    expect(hidden('C2V_RenderLayer', {}, ['source'], { source: 'C2V_LAYER' })).not.toContain('fps')
  })
  it('every effect that takes a picture shows its picture inputs', () => {
    for (const [name, e] of Object.entries(effects.effects as Record<string, { params?: Record<string, { type: string }> }>)) {
      const wants = Object.values(e.params ?? {}).some((p) => p.type === 'image')
      expect([name, !hidden('C2V_Effect', { effect: name }).has('image')]).toEqual([name, wants])
    }
  })
})

it('gives a node its widgets and leaves type, default and tooltip', () => {
  const def = { name: 'C2V_CalloutLayer', input: { required: { target: ['STRING', { default: '0.45, 0.55', tooltip: 'x' }] as [unknown, Record<string, unknown>] } } }
  giveWidgets(def)
  expect(def.input.required.target).toEqual(['STRING', { default: '0.45, 0.55', tooltip: 'x', widgetType: 'C2V_VECTOR', labels: ['x', 'y'], pick: true }])
})
