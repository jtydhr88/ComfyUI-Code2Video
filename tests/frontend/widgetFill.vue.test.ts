import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { createWidgetI18n } from '../../src/vue/i18n'
import FillEditor from '../../src/vue/fill/FillEditor.vue'
import WidgetFill from '../../src/vue/fill/WidgetFill.vue'
import { fakeHost, mountWidget } from './widgetHost'

const GRAD = '{"type": "linear", "angle": 90, "stops": [[0, "#ff0000"], [1, "#0000ff"]]}'

function editor (value: string) {
  const changes: [string, boolean][] = []
  const w = mount(FillEditor, {
    props: { value, onChange: (t: string, tr: boolean) => { changes.push([t, tr]) } },
    global: { plugins: [createWidgetI18n('en')] },
    attachTo: document.body,
  })
  return { w, changes }
}

describe('WidgetFill', () => {
  it('shows a solid colour as text and a gradient as a summary', async () => {
    const { host } = fakeHost({}, {}, 'C2V_ShapeLayer', 'fill')
    const w = mountWidget(WidgetFill, '#ff8800', host)
    expect((w.get('[data-part="fill-text"]').element as HTMLInputElement).value).toBe('#ff8800')
    await w.setProps({ modelValue: '{{white}}' })
    expect((w.get('[data-part="fill-swatch"]').element as HTMLElement).style.backgroundImage).toContain('255,51,68')
    await w.setProps({ modelValue: GRAD })
    expect(w.get('[data-part="fill-summary"]').text()).toBe('Linear gradient · 2 stops')
  })

  it('writes typed text once on Enter', async () => {
    const { host } = fakeHost({}, {}, 'C2V_ShapeLayer', 'fill')
    const w = mountWidget(WidgetFill, '#ff8800', host)
    const input = w.get('[data-part="fill-text"]')
    await input.setValue('red')
    await input.trigger('blur')
    expect(w.props('modelValue')).toBe('red')
    expect(host.commit).toHaveBeenCalledTimes(1)
  })
})

describe('FillEditor', () => {
  it('switches the kind', async () => {
    const { w, changes } = editor('#336699')
    await nextTick()
    await w.findAll('button[role="radio"], [data-reka-collection-item]').find((b) => b.text() === 'Radial')!.trigger('click')
    expect(changes.at(-1)![1]).toBe(false)
    expect(JSON.parse(changes.at(-1)![0]).type).toBe('radial')
  })

  it('adds a stop on double-click and removes it with Delete', async () => {
    const { w, changes } = editor(GRAD)
    await nextTick()
    const bar = w.get('[data-part="gradient-bar"]')
    ;(bar.element as HTMLElement).getBoundingClientRect = () => ({ left: 0, width: 100, top: 0, bottom: 34, right: 100, height: 34, x: 0, y: 0, toJSON: () => ({}) })
    await bar.trigger('dblclick', { clientX: 50 })
    expect(JSON.parse(changes.at(-1)![0]).stops).toHaveLength(3)
    await w.setProps({ value: changes.at(-1)![0] })
    await w.get('[data-part="fill-editor"]').trigger('keydown', { key: 'Delete' })
    expect(JSON.parse(changes.at(-1)![0]).stops).toHaveLength(2)
  })

  it('reverses the stops', async () => {
    const { w, changes } = editor(GRAD)
    await nextTick()
    await w.findAll('button').find((b) => b.text() === 'Reverse')!.trigger('click')
    expect(JSON.parse(changes.at(-1)![0]).stops).toEqual([[0, '#0000ff'], [1, '#ff0000']])
  })

  it('edits the selected stop colour through the hex field', async () => {
    const { w, changes } = editor(GRAD)
    await nextTick()
    const hex = w.get('[data-part="color-hex"]')
    await hex.setValue('00ff00')
    await hex.trigger('keydown', { key: 'Enter' })
    expect(JSON.parse(changes.at(-1)![0]).stops[0]).toEqual([0, '#00ff00'])
    expect(changes.at(-1)![1]).toBe(false)
  })
})
