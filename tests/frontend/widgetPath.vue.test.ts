import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'

import { createWidgetI18n } from '../../src/vue/i18n'
import WidgetPath from '../../src/vue/path/WidgetPath.vue'
import { WIDGET_HOST, type WidgetHost } from '../../src/vue/widgetHost'

function fakeHost (siblings: Record<string, unknown>, spec: Record<string, unknown>) {
  const refs = new Map<string, ReturnType<typeof ref>>()
  const host: WidgetHost = {
    nodeId: () => '7',
    comfyClass: 'C2V_MotionPath',
    inputName: 'path',
    spec,
    linked: ref(false),
    sibling: <T>(name: string) => {
      if (!refs.has(name)) refs.set(name, ref(siblings[name]))
      return refs.get(name) as never as ReturnType<typeof ref<T | undefined>>
    },
    inputLinked: () => ref(false),
    commit: vi.fn(),
    preview: vi.fn(),
    describe: vi.fn(async () => null),
    frameUrl: () => '',
  }
  return { host, refs }
}

function render (modelValue: string, siblings: Record<string, unknown>, spec: Record<string, unknown> = { pathSpace: 'canvas', pathPoints: 'points' }) {
  const { host, refs } = fakeHost(siblings, spec)
  const wrapper = mount(WidgetPath, {
    props: { modelValue, 'onUpdate:modelValue': (v: string) => wrapper.setProps({ modelValue: v }) },
    global: { plugins: [createWidgetI18n('en')], provide: { [WIDGET_HOST as symbol]: host } },
    attachTo: document.body,
  })
  return { wrapper, host, refs }
}

describe('WidgetPath', () => {
  it('shows the path it was given', () => {
    const { wrapper } = render('M 0.1 0.8 C 0.3 0.05, 0.7 0.05, 0.9 0.8', { points: '', smooth: true, closed: false })
    expect(wrapper.get('[data-part="path-value"]').text()).toBe('M 0.1 0.8 C 0.3 0.05, 0.7 0.05, 0.9 0.8')
    expect(wrapper.get('button[value="bezier"]').attributes('aria-label')).toBe('Bezier')
    expect(wrapper.get('button[value="bezier"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('[data-part="path-toolbar"]').text()).toBe('path')
  })

  it('switches bezier to points, writes the sibling and clears its own value', async () => {
    const { wrapper, host, refs } = render('M 0.1 0.8 L 0.9 0.8', { points: '', smooth: false, closed: false })
    await wrapper.get('button[value="points"]').trigger('click')
    await nextTick()
    expect(refs.get('points')!.value).toBe('[[0.1, 0.8], [0.9, 0.8]]')
    expect(wrapper.props('modelValue')).toBe('')
    expect(host.commit).toHaveBeenCalled()
  })

  it('re-renders from an external value change', async () => {
    const { wrapper, refs } = render('', { points: '[[0.2, 0.2], [0.8, 0.8]]', smooth: true, closed: false })
    expect(wrapper.get('[data-part="path-value"]').text()).toBe('[[0.2, 0.2], [0.8, 0.8]]')
    refs.get('points')!.value = ''
    await wrapper.setProps({ modelValue: 'M 0 0 L 1 1' })
    expect(wrapper.get('[data-part="path-value"]').text()).toBe('M 0 0 L 1 1')
  })

  it('has only the bezier mode where the input has no points sibling', () => {
    const { wrapper } = render('M 0 0 L 1 1', {}, { pathSpace: 'shape' })
    expect(wrapper.find('button[value="points"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('0-1 box of the shape.')
  })
})
