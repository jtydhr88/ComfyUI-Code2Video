import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { dropOldParams } from '../../src/core/presetParams'
import ScrubNumber from '../../src/vue/common/ScrubNumber.vue'

describe('a number field', () => {
  function field (modelValue: number) {
    const written: number[] = []
    const w = mount(ScrubNumber, { props: { modelValue, step: 0.01, 'onUpdate:modelValue': (v: number) => { written.push(v); void w.setProps({ modelValue: v }) }, onCommit: (v: number) => { written.push(v) } } })
    return { w, input: w.get('input'), written }
  }

  it('shows the stored value and writes nothing on focus and blur', async () => {
    const { input, written } = field(0.055)
    expect((input.element as HTMLInputElement).value).toBe('0.055')
    await input.trigger('focus')
    await input.trigger('blur')
    expect(written).toEqual([])
  })

  it('writes what is typed', async () => {
    const { input, written } = field(0.055)
    await input.trigger('focus')
    await input.setValue('0.0725')
    await input.trigger('blur')
    expect(written).toEqual([0.0725, 0.0725])
  })
})

it('keeps the params the new preset has', () => {
  expect(dropOldParams('{"smoothness": 0.5, "persp": 1}', ['persp'])).toBe('{"persp":1}')
  expect(dropOldParams('{"smoothness": 0.5}', ['smoothness'])).toBe('{"smoothness": 0.5}')
  expect(dropOldParams('{"smoothness": 0.5}', [])).toBe('{}')
  expect(dropOldParams('{broken', [])).toBe('{broken')
})
