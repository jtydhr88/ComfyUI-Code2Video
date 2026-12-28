import { describe, expect, it } from 'vitest'
import { ref } from 'vue'

import { indentSelection, tokenizeGlsl } from '../../src/core/glsl'
import WidgetCode from '../../src/vue/code/WidgetCode.vue'
import { fakeHost, mountWidget } from './widgetHost'

const SRC = 'uniform float uAmount;\n// tint\nvoid main() { fragColor0 = vec4(uAmount * 2.0); }'

describe('glsl tokens', () => {
  it('classes keywords, types, builtins, numbers, comments, preprocessor and uniforms', () => {
    const kinds = new Map(tokenizeGlsl('#version 300 es\nuniform float amt; // c\nvoid main() { float x = mix(amt, 1.5, u_y); }')
      .filter((t) => t.kind).map((t) => [t.text.trim(), t.kind]))
    expect(kinds.get('#version 300 es')).toBe('preprocessor')
    expect(kinds.get('uniform')).toBe('keyword')
    expect(kinds.get('float')).toBe('type')
    expect(kinds.get('amt')).toBe('uniform')
    expect(kinds.get('// c')).toBe('comment')
    expect(kinds.get('mix')).toBe('builtin')
    expect(kinds.get('1.5')).toBe('number')
    expect(kinds.get('u_y')).toBe('uniform')
  })

  it('keeps every character', () => {
    expect(tokenizeGlsl(SRC).map((t) => t.text).join('')).toBe(SRC)
  })

  it('indents with two spaces over the selection', () => {
    expect(indentSelection('abcdef', 2, 4)).toEqual({ text: 'ab  ef', caret: 4 })
  })
})

describe('WidgetCode', () => {
  it('highlights the source and numbers the lines', () => {
    const { host } = fakeHost()
    const w = mountWidget(WidgetCode, SRC, host)
    expect(w.get('[data-part="code-highlight"]').text()).toContain('void main()')
    expect(w.find('.cv\\:text-chart-3').text()).toBe('uAmount')
    expect(w.text()).toContain('1\n2\n3')
  })

  it('is headed by the name the node shows for the input', () => {
    const { host } = fakeHost({}, {}, 'C2V_ShaderLayer', 'code')
    const w = mountWidget(WidgetCode, SRC, { ...host, label: ref('代码') }, 'zh')
    expect(w.get('span').text()).toBe('代码')
  })

  it('previews while typing and commits once on blur', async () => {
    const { host } = fakeHost()
    const w = mountWidget(WidgetCode, SRC, host)
    const ta = w.get('textarea')
    await ta.setValue('void main() {}')
    expect(w.props('modelValue')).toBe('void main() {}')
    expect(host.preview).toHaveBeenCalled()
    expect(host.commit).not.toHaveBeenCalled()
    await ta.trigger('blur')
    await ta.trigger('blur')
    expect(host.commit).toHaveBeenCalledTimes(1)
  })

  it('commits on Ctrl+S and Ctrl+Enter, indents on Tab', async () => {
    const { host } = fakeHost()
    const w = mountWidget(WidgetCode, 'ab', host)
    const ta = w.get('textarea')
    ;(ta.element as HTMLTextAreaElement).setSelectionRange(1, 1)
    await ta.trigger('keydown', { key: 'Tab' })
    expect(w.props('modelValue')).toBe('a  b')
    await ta.trigger('keydown', { key: 's', ctrlKey: true })
    expect(host.commit).toHaveBeenCalledTimes(1)
    await ta.setValue('x')
    await ta.trigger('keydown', { key: 'Enter', metaKey: true })
    expect(host.commit).toHaveBeenCalledTimes(2)
  })

  it('follows an external value and is read-only when linked', async () => {
    const { host } = fakeHost()
    host.linked.value = true
    const w = mountWidget(WidgetCode, 'a', host)
    await w.setProps({ modelValue: 'float b;' })
    expect((w.get('textarea').element as HTMLTextAreaElement).value).toBe('float b;')
    expect(w.get('textarea').attributes('readonly')).toBeDefined()
  })
})
