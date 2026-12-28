import { describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import WidgetKeyframes from '../../src/vue/keyframes/WidgetKeyframes.vue'
import { fakeHost, mountWidget } from './widgetHost'

function render (text: string, siblings: Record<string, unknown> = { easing: 'easeInOutCubic' }) {
  const { host, refs } = fakeHost(siblings, {}, 'C2V_Keyframes', 'keys')
  const w = mountWidget(WidgetKeyframes, text, host)
  return { w, host, refs }
}

describe('WidgetKeyframes table', () => {
  it('lists the keys with the default easing on keys that name none', () => {
    const { w } = render('0: 0\n1: [1, 2] easeIn\n2: #ff0000')
    const rows = w.findAll('[data-part="key-row"]')
    expect(rows).toHaveLength(3)
    expect(rows[0].get('[data-part="key-ease"]').text()).toBe('easeInOutCubic')
    expect(rows[1].get('[data-part="key-ease"]').text()).toBe('easeIn')
    expect(rows[1].findAll('[data-part="scrub-number"]')).toHaveLength(3)
    expect(rows[2].find('[data-part="color-field"]').exists()).toBe(true)
  })

  it('adds a key after the selected one, swaps, deletes, one commit each, keeping comments', async () => {
    const { w, host } = render('# lead\n0: 0 # first\n2: 1')
    await w.findAll('[data-part="key-row"]')[0].trigger('pointerdown')
    await w.get('[data-part="key-add"]').trigger('click')
    expect(w.props('modelValue')).toBe('# lead\n0: 0 # first\n1: 0\n2: 1')
    await w.findAll('[data-part="key-row"]')[1].findAll('button').find((b) => b.attributes('aria-label') === 'Swap value and easing with the key below')!.trigger('click')
    expect(w.props('modelValue')).toBe('# lead\n0: 0 # first\n1: 1\n2: 0')
    await w.findAll('[data-part="key-row"]')[0].findAll('button').find((b) => b.attributes('aria-label') === 'Delete this key')!.trigger('click')
    expect(w.props('modelValue')).toBe('# lead\n1: 1\n2: 0')
    expect(host.commit).toHaveBeenCalledTimes(3)
  })

  it('names the times beats when the node counts beats', async () => {
    const { w, refs } = render('0: 0\n4.5: 1', { easing: 'linear', time_unit: 'beats' })
    expect(w.get('[data-part="key-table"]').text()).toContain('Time (beats)')
    refs.get('time_unit')!.value = 'seconds'
    await nextTick()
    expect(w.get('[data-part="key-table"]').text()).toContain('Time (s)')
  })

  it('edits a text value and flags one it cannot read', async () => {
    const { w } = render('0: in\n1: out')
    const input = w.findAll('[data-part="key-value"] input')[1]
    await input.setValue('{"a": 1}')
    await input.trigger('blur')
    expect(w.props('modelValue')).toBe('0: in\n1: {"a": 1}')
    await input.setValue('{bad')
    await input.trigger('blur')
    expect(input.attributes('aria-invalid')).toBe('true')
  })

  it('shows the parse error and re-renders when the text is fixed', async () => {
    const { w } = render('0: 0\n1')
    expect(w.get('[data-part="key-error"]').text()).toContain("expected 'time: value'")
    await w.setProps({ modelValue: '0: 0\n1: 2' })
    expect(w.findAll('[data-part="key-row"]')).toHaveLength(2)
  })

  it('shows an easing picked in the open editor', async () => {
    const { w } = render('0: 0 easeIn\n1: 1')
    await w.get('[data-part="key-ease"]').trigger('click')
    const pick = await vi.waitFor(() => document.querySelector<HTMLElement>('[data-ease="easeOutBack"]') ?? Promise.reject(new Error('closed')))
    pick.click()
    await nextTick()
    expect(w.props('modelValue')).toBe('0: 0 easeOutBack\n1: 1')
    expect(w.get('[data-part="key-ease"]').text()).toBe('easeOutBack')
  })

  it('follows the default easing', async () => {
    const { w, refs } = render('0: 0\n1: 1')
    refs.get('easing')!.value = 'easeOutBack'
    await nextTick()
    expect(w.get('[data-part="key-ease"]').text()).toBe('easeOutBack')
  })
})
