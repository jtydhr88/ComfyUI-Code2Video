import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { comboEasing, curvePath, easeMode, enterMode, moveHandle, writeCombo } from '../../src/core/easeEdit'
import EaseEditor from '../../src/vue/easing/EaseEditor.vue'
import WidgetEasing from '../../src/vue/easing/WidgetEasing.vue'
import { createWidgetI18n } from '../../src/vue/i18n'
import { fakeHost, mountWidget } from './widgetHost'

const OPTIONS = ['auto', 'linear', 'easeIn', 'easeOutCubic']

describe('easing logic', () => {
  it('reads the combo and its custom sibling', () => {
    expect(comboEasing('easeIn', '')).toBe('easeIn')
    expect(comboEasing('easeIn', 'bezier(0.1, 0.2, 0.3, 1)')).toEqual([0.1, 0.2, 0.3, 1])
    expect(comboEasing('auto', undefined)).toBeNull()
    expect(comboEasing('curve', '')).toBe('linear')
  })

  it('writes names to the combo and the rest to the custom text', () => {
    expect(writeCombo('easeIn', OPTIONS)).toEqual({ combo: 'easeIn', custom: '' })
    expect(writeCombo([0.1, 0, 0.2, 1], OPTIONS)).toEqual({ custom: 'bezier(0.1, 0, 0.2, 1)' })
    expect(writeCombo('steps(3, start)', OPTIONS)).toEqual({ custom: 'steps(3, start)' })
  })

  it('modes, handle snapping and curve paths', () => {
    expect(easeMode('spring(170, 12, 1)')).toBe('spring')
    expect(enterMode('bezier', 'easeIn')).toEqual([0.42, 0, 1, 1])
    expect(moveHandle([0, 0, 1, 1], 1, 1.4, 0.333, true)).toEqual([0, 0, 1, 0.35])
    expect(curvePath('hold', 2)).toBe('M0.000 1.000L0.500 1.000L1.000 0.000')
  })
})

function editor (props: Record<string, unknown>) {
  const changes: [unknown, boolean][] = []
  const w = mount(EaseEditor, {
    props: { ...props, onChange: (e: unknown, tr: boolean) => { changes.push([e, tr]) } },
    global: { plugins: [createWidgetI18n('en')] },
    attachTo: document.body,
  })
  return { w, changes }
}

describe('EaseEditor', () => {
  it('limits presets to the allowed names and picks one', async () => {
    const { w, changes } = editor({ value: 'linear', presets: OPTIONS, parametric: false })
    expect(w.findAll('[data-ease]').map((b) => b.attributes('data-ease')).sort()).toEqual([...OPTIONS].sort())
    expect(w.find('[role="group"]').exists()).toBe(false)
    await w.get('[data-ease="easeOutCubic"]').trigger('click')
    expect(changes).toEqual([['easeOutCubic', false]])
  })

  it('switches to steps and spring with their defaults and edits them', async () => {
    const { w, changes } = editor({ value: 'easeIn' })
    await w.findAll('button').find((b) => b.text() === 'Steps')!.trigger('click')
    expect(changes.at(-1)).toEqual(['steps(4)', false])
    await w.get('[data-part="ease-jump"]').setValue('start')
    expect(changes.at(-1)).toEqual(['steps(4, start)', false])
    await w.findAll('button').find((b) => b.text() === 'Spring')!.trigger('click')
    expect(changes.at(-1)).toEqual(['spring(170, 12, 1)', false])
  })

  it('reads typed bezier numbers and flags bad ones', async () => {
    const { w, changes } = editor({ value: [0.42, 0, 0.58, 1] })
    const input = w.get('[data-part="ease-bezier"]')
    await input.setValue('0.2, 0, 2, 1')
    await input.trigger('blur')
    expect(input.attributes('aria-invalid')).toBe('true')
    await input.setValue('0.2, -0.5, 0.8, 1.5')
    await input.trigger('keydown', { key: 'Enter' })
    expect(changes.at(-1)).toEqual([[0.2, -0.5, 0.8, 1.5], false])
  })

  it('shows handles only when parametric', () => {
    expect(editor({ value: 'easeIn' }).w.findAll('[data-part="ease-handle"]')).toHaveLength(2)
    expect(editor({ value: 'easeIn', parametric: false }).w.findAll('[data-part="ease-handle"]')).toHaveLength(0)
  })
})

describe('WidgetEasing', () => {
  it('shows the custom text over the combo and writes presets back to the combo', async () => {
    const { host, refs } = fakeHost({ easing_custom: 'spring(100, 10, 1)' }, { options: OPTIONS, easingCustom: 'easing_custom' }, 'C2V_TextAnimator', 'easing')
    const w = mountWidget(WidgetEasing, 'auto', host)
    expect(w.get('[data-part="easing-label"]').text()).toBe('spring(100, 10, 1)')
    await w.get('[data-part="easing-trigger"]').trigger('click')
    await flushPromises()
    w.findComponent(EaseEditor).vm.$emit('change', 'easeIn', false)
    await nextTick()
    expect(w.props('modelValue')).toBe('easeIn')
    expect(refs.get('easing_custom')!.value).toBe('')
    expect(host.commit).toHaveBeenCalledTimes(1)
    w.unmount()
  })

  it('steps through the combo options with the arrows', async () => {
    const { host } = fakeHost({}, { options: OPTIONS }, 'C2V_Stagger', 'easing')
    const w = mountWidget(WidgetEasing, 'easeOutCubic', host)
    await w.get('[aria-label="Next easing"]').trigger('click')
    expect(w.props('modelValue')).toBe('auto')
    await w.get('[aria-label="Previous easing"]').trigger('click')
    expect(w.props('modelValue')).toBe('easeOutCubic')
  })
})
