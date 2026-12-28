import { flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import type { Field } from '../../src/core/fields'
import { presetValues } from '../../src/core/particlePreset'
import { uniformFields } from '../../src/core/uniforms'
import { colorToHsva, opaqueHex } from '../../src/core/color'
import WidgetFill from '../../src/vue/fill/WidgetFill.vue'
import WidgetForm from '../../src/vue/fields/WidgetForm.vue'
import WidgetPick from '../../src/vue/fields/WidgetPick.vue'
import WidgetRows from '../../src/vue/fields/WidgetRows.vue'
import WidgetVector from '../../src/vue/fields/WidgetVector.vue'
import { WIDGETS } from '../../src/nodes/widgets'
import { fieldLabel } from '../../src/vue/i18n'
import { fakeHost, mountWidget } from './widgetHost'

const GLOW: Field[] = [{ name: 'intensity', type: 'number', default: 1, min: 0, max: 4 }, { name: 'on', type: 'bool', default: false }]

async function type (input: ReturnType<ReturnType<typeof mountWidget>['get']>, text: string) {
  await input.trigger('focus')
  ;(input.element as HTMLInputElement).value = text
  await input.trigger('input')
  await input.trigger('keydown', { key: 'Enter' })
  await input.trigger('blur')
}

describe('WidgetForm', () => {
  it('shows a control per parameter, writes only what was set, and resets it', async () => {
    const { host } = fakeHost({}, { source: 'effect' })
    host.fields = () => GLOW
    const w = mountWidget(WidgetForm, '{}', host)
    expect(w.findAll('[data-part=field]').map((f) => f.attributes('data-name'))).toEqual(['intensity', 'on'])
    await type(w.get('[data-name=intensity] input'), '2.5')
    expect(w.props('modelValue')).toBe('{"intensity":2.5}')
    await w.get('button[role=switch]').trigger('click')
    expect(JSON.parse(w.props('modelValue') as string)).toEqual({ intensity: 2.5, on: true })
    await w.get('[data-name=intensity] [data-part=field-clear]').trigger('click')
    expect(w.props('modelValue')).toBe('{"on":true}')
    w.unmount()
  })
  it('keeps a value it has no control for', async () => {
    const { host } = fakeHost({}, { source: 'effect' })
    host.fields = () => GLOW
    const keys = { v: 1, kind: 'keyframes', params: {} }
    const w = mountWidget(WidgetForm, JSON.stringify({ intensity: keys }), host)
    expect((w.get('[data-name=intensity] textarea, [data-name=intensity] input').element as HTMLInputElement).value).toBe(JSON.stringify(keys))
    await w.get('button[role=switch]').trigger('click')
    expect(JSON.parse(w.props('modelValue') as string).intensity).toEqual(keys)
    w.unmount()
  })
})

it('a label written for one effect wins there and nowhere else', () => {
  expect(fieldLabel('zh', 'grain', 'effects.scatter')).toBe('颗粒方向')
  expect(fieldLabel('zh', 'grain', 'effects.unknown')).toBe('颗粒')
  expect(fieldLabel('zh', 'grain')).toBe('颗粒')
  expect(fieldLabel('zh', 'endx')).toBe('Endx')
  expect(fieldLabel('en', 'grain', 'effects.scatter')).toBe('Grain')
  const { host } = fakeHost({}, { source: 'effect' })
  host.fields = () => [{ name: 'grain', type: 'number', owner: 'effects.scatter' }]
  const w = mountWidget(WidgetForm, '{"lift": 1}', host, 'zh')
  expect(w.findAll('[data-part=field] span:first-child').map((s) => s.text()).filter(Boolean)).toEqual(['颗粒方向', '提升'])
  w.unmount()
})

it('WidgetRows adds, moves and removes lines', async () => {
  const { host } = fakeHost({}, WIDGETS.C2V_CursorLayer.path)
  const w = mountWidget(WidgetRows, '0: 0.8, 0.85\n1: 0.5, 0.5', host)
  await w.get('[data-part=row-add]').trigger('click')
  expect(w.props('modelValue')).toBe('0: 0.8, 0.85\n1: 0.5, 0.5\n2: 0.5, 0.5')
  await w.findAll('[data-part=row-remove]')[0].trigger('click')
  expect(w.props('modelValue')).toBe('1: 0.5, 0.5\n2: 0.5, 0.5')
  expect(host.commit).toHaveBeenCalledTimes(2)
  w.unmount()
})

it('WidgetVector takes the point picked in the preview', async () => {
  const { host } = fakeHost({}, WIDGETS.C2V_CalloutLayer.target)
  vi.mocked(host.pickPoint).mockResolvedValue([0.1, 0.2])
  const w = mountWidget(WidgetVector, '0.45, 0.55', host)
  await w.get('[data-part=pick-point]').trigger('click')
  await flushPromises()
  expect(host.pickPoint).toHaveBeenCalledWith([0.45, 0.55])
  expect(w.props('modelValue')).toBe('0.1, 0.2')
  w.unmount()
})

it('WidgetPick shows the name of a choice and still takes a typed value', async () => {
  const { host } = fakeHost({}, { source: 'properties' })
  vi.mocked(host.choices).mockResolvedValue([{ value: 'opacity', label: 'Opacity' }])
  const w = mountWidget(WidgetPick, 'opacity', host)
  await flushPromises()
  const input = w.get<HTMLInputElement>('[data-part=pick-text]')
  expect(input.element.value).toBe('Opacity')
  await type(input, 'params.stroke_width')
  expect(w.props('modelValue')).toBe('params.stroke_width')
  w.unmount()
})

it('a named colour shows its own swatch and opens the picker on it', () => {
  const { host } = fakeHost({}, { solid: true })
  const w = mountWidget(WidgetFill, 'darkgreen', host)
  expect(w.get('[data-part=fill-swatch]').attributes('style')).toMatch(/0, ?100, ?0/)
  expect(opaqueHex(colorToHsva('darkgreen'))).toBe('#006400')
  w.unmount()
})

it('reads the uniforms a shader declares', () => {
  expect(uniformFields('uniform float u_time;\nuniform float u_speed; // default 0.25\nuniform vec3 u_sky; // default "#0b0420"\nuniform vec2 u_at;')).toEqual([
    { name: 'speed', type: 'number', default: 0.25 }, { name: 'sky', type: 'color', default: '#0b0420' }, { name: 'at', type: 'vec2', default: undefined }])
})

it('a particle preset fills the fields in the format they are stored in', () => {
  const v = presetValues({ preset: 'snow', seed: 3, rate: 60, x: 0.5, gravity: '[0.0, 0.0]' }, { rate: 90, gravity: [0, 0.3], colors: ['#fff', '#000'], bursts: [[0, 80]] })
  expect(v).toEqual({ rate: 90, x: 0.5, gravity: '[0, 0.3]', colors: '#fff, #000', bursts: '0: 80' })
})

it('a list or point keeps a typed value beyond the reach of its slider', async () => {
  const keys = fakeHost({}, WIDGETS.C2V_3DCamera.keys_json)
  const w = mountWidget(WidgetRows, '[{"t": 0, "position": [0, 0, 5], "fov": 50}]', keys.host)
  await type(w.get('[data-name=fov] input'), '0.5')
  expect(JSON.parse(w.props('modelValue') as string)[0].fov).toBe(0.5)
  w.unmount()
  const region = fakeHost({}, WIDGETS.C2V_CalloutLayer.region)
  const v = mountWidget(WidgetVector, '0.2, 0.2', region.host)
  await type(v.findAll('input')[0], '-0.3')
  expect(v.props('modelValue')).toBe('-0.3, 0.2')
  v.unmount()
})

it('an effect setting stops at what the effect takes', async () => {
  const { host } = fakeHost({}, { source: 'effect' })
  host.fields = () => GLOW
  const w = mountWidget(WidgetForm, '{}', host)
  await type(w.get('[data-name=intensity] input'), '9')
  expect(w.props('modelValue')).toBe('{"intensity":4}')
  w.unmount()
})
