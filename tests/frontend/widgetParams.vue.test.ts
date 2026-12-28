import { describe, expect, it, vi } from 'vitest'

import { parseParams, withDefault } from '../../src/core/paramsDoc'
import PickInput from '../../src/vue/common/PickInput.vue'
import Tip from '../../src/vue/common/Tip.vue'
import WidgetParams from '../../src/vue/params/WidgetParams.vue'
import { fakeHost, mountWidget } from './widgetHost'

const TEXT = JSON.stringify({
  title: { type: 'string', default: 'Hello', label: 'Title', doc: 'the big words' },
  accent: { type: 'color', default: '#5fd4ff' },
  size: { type: 'number', default: 0.14 },
  on: { type: 'bool', default: true },
  rows: { type: 'json', default: [1, 2] },
})

describe('parameters', () => {
  it('reads label, type and value and changes only the default', () => {
    expect(parseParams(TEXT).params.map((p) => [p.name, p.label, p.type])).toEqual([
      ['title', 'Title', 'string'], ['accent', 'accent', 'color'], ['size', 'size', 'number'], ['on', 'on', 'bool'], ['rows', 'rows', 'json']])
    const changed = JSON.parse(withDefault(TEXT, 'title', 'Bye'))
    expect(changed.title).toEqual({ type: 'string', default: 'Bye', label: 'Title', doc: 'the big words' })
    expect(Object.keys(changed)).toEqual(['title', 'accent', 'size', 'on', 'rows'])
    expect(parseParams('{').error).not.toBe('')
    expect(parseParams('[1]').error).not.toBe('')
  })
})

it('names its fields in the language of the page', () => {
  const text = JSON.stringify({ title: { type: 'string', default: 'Hi', label: 'Headline', labels: { zh: '大标题' } }, on: { type: 'bool', default: true, label: 'On' } })
  expect(parseParams(text, 'zh').params.map((p) => p.label)).toEqual(['大标题', 'On'])
  expect(parseParams(text).params.map((p) => p.label)).toEqual(['Headline', 'On'])
})

it('says what a field is for in the language of the page', async () => {
  const text = JSON.stringify({ title: { type: 'string', default: 'Hi', doc: 'the big words', docs: { zh: '大标题上的字' } }, note: { type: 'string', default: '', doc: 'small print' }, on: { type: 'bool', default: true } })
  expect(parseParams(text, 'zh').params.map((p) => p.tip)).toEqual(['大标题上的字', 'small print', ''])
  expect(parseParams(text).params.map((p) => p.tip)).toEqual(['the big words', 'small print', ''])
  const { host } = fakeHost({}, {}, 'C2V_CompositionParams', 'params')
  for (const [language, tip] of [['zh', '大标题上的字'], ['en', 'the big words']]) {
    const w = mountWidget(WidgetParams, text, host, language)
    expect(w.findAllComponents(Tip)[0].props('text').split('\n')[0]).toBe(tip)
    w.unmount()
  }
})

it('takes the choices and the limits a parameter declares', () => {
  const [look, size] = parseParams(JSON.stringify({ look: { type: 'string', default: 'a', options: ['a', 'b'] }, size: { type: 'number', default: 1, min: 0, max: 4, step: 0.5 } })).params
  expect(look).toMatchObject({ type: 'enum', options: ['a', 'b'] })
  expect(size).toMatchObject({ type: 'number', min: 0, max: 4, step: 0.5 })
})

it('a number with choices is a list and stays a number', async () => {
  const { host } = fakeHost({}, {}, 'C2V_CompositionParams', 'params')
  const w = mountWidget(WidgetParams, JSON.stringify({ fps: { type: 'int', default: 24, options: [24, 30, 60] }, k: { type: 'number', default: 0.5, options: [0.5, 1.25] } }), host)
  expect(w.findAll('[data-part=scrub-number]')).toHaveLength(0)
  expect((w.get('[data-name=fps] [data-part=pick-text]').element as HTMLInputElement).value).toBe('24')
  const [fps, k] = w.findAllComponents(PickInput)
  fps.vm.$emit('change', '60')
  await w.vm.$nextTick()
  k.vm.$emit('change', '1.25')
  await w.vm.$nextTick()
  const now = JSON.parse(w.props('modelValue') as string)
  expect([now.fps.default, now.k.default]).toEqual([60, 1.25])
  w.unmount()
})

describe('WidgetParams', () => {
  const value = (w: ReturnType<typeof mountWidget>) => JSON.parse(w.props('modelValue') as string)

  it('shows one labelled field per parameter and writes an edit as one step', async () => {
    const { host } = fakeHost({}, {}, 'C2V_CompositionParams', 'params')
    const w = mountWidget(WidgetParams, TEXT, host)
    expect(w.findAll('[data-part=param]').map((r) => r.get('span').text())).toEqual(['Title', 'accent', 'size', 'on', 'rows'])
    const title = w.get<HTMLInputElement>('input[aria-label=Title]')
    title.element.value = 'Goodbye'
    await title.trigger('input')
    expect(value(w).title.default).toBe('Goodbye')
    expect(host.commit).not.toHaveBeenCalled()
    await title.trigger('blur')
    expect(host.commit).toHaveBeenCalledTimes(1)
    await w.get('button[role=switch]').trigger('click')
    expect(value(w).on.default).toBe(false)
    const rows = w.get<HTMLTextAreaElement>('textarea[aria-label=rows]')
    rows.element.value = '[1, '
    await rows.trigger('input')
    await rows.trigger('blur')
    expect(rows.attributes('aria-invalid')).toBe('true')
    expect(value(w).rows.default).toEqual([1, 2])
    rows.element.value = '[3]'
    await rows.trigger('input')
    await rows.trigger('blur')
    expect(value(w).rows.default).toEqual([3])
    w.unmount()
  })

  it('says what is wrong with JSON that cannot be read, and is locked when connected', () => {
    const { host } = fakeHost({}, {}, 'C2V_CompositionParams', 'params')
    const broken = mountWidget(WidgetParams, '{"a": ', host)
    expect(broken.get('[role=alert]').text()).toContain('The JSON cannot be read')
    broken.unmount()
    ;(host.linked as { value: boolean }).value = true
    const w = mountWidget(WidgetParams, TEXT, { ...host, commit: vi.fn() })
    expect(w.get('input[aria-label=Title]').attributes('disabled')).toBeDefined()
    w.unmount()
  })
})
