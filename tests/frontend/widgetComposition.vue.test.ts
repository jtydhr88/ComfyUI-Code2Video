import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import { PreviewClient } from '../../src/core/previewClient'
import type { PreviewInfo } from '../../src/core/types'
import { COMPOSITION_HOST, type CompositionHost } from '../../src/vue/composition/host'
import WidgetComposition from '../../src/vue/composition/WidgetComposition.vue'
import { createWidgetI18n } from '../../src/vue/i18n'

const info: PreviewInfo = {
  id: 'abc', width: 640, height: 360, fps: 30, frames: 90, duration: 3, audio: false,
  layers: [
    { path: '0', parent: null, depth: 0, kind: 'background', id: null, name: 'Back', start: 0, end: 3, local_start: 0, duration: null, chain: [], source: { node: '4', class_type: 'C2V_BackgroundLayer', derived_by: [], start: { node: '4', input: 'start', value: 0, offset: 0 }, duration: { node: '4', input: 'duration', value: 0, auto: true } } },
    { path: '1', parent: null, depth: 0, kind: 'text', id: null, name: 'Title', start: 1, end: 2, local_start: 1, duration: 1, chain: [], source: { node: '7', class_type: 'C2V_TextLayer', derived_by: ['8'], start: { node: '7', input: 'start', value: 1, offset: 0 }, duration: { node: '7', input: 'duration', value: 1 } } },
  ],
  native: { available: true, covered: true, uncovered: [], message: '' },
}

class FakeWs {
  static OPEN = 1
  readyState = 0
  binaryType = ''
  onopen: (() => void) | null = null
  onmessage: (() => void) | null = null
  onerror: (() => void) | null = null
  onclose: (() => void) | null = null
  sent: string[] = []
  constructor () { queueMicrotask(() => { this.readyState = 1; this.onopen?.() }) }
  send (m: string) { this.sent.push(m) }
  close () {}
}

function render (described: PreviewInfo = info) {
  vi.stubGlobal('WebSocket', FakeWs)
  const client = new PreviewClient({ apiURL: (route) => 'http://x' + route, fetchApi: vi.fn(async () => new Response(JSON.stringify(described), { status: 200 })) })
  let registered = 0
  const host: CompositionHost = {
    client,
    nodeId: () => '20',
    getPrompt: vi.fn(async () => ({ 20: { class_type: 'C2V_Composition', inputs: {} }, 3: { class_type: 'C2V_Beats', inputs: { times: '[1.5]' } } })),
    apply: vi.fn(),
    undo: vi.fn(),
    redo: vi.fn(),
    selectNode: vi.fn(), mark: vi.fn(),
    register: () => { registered++; return () => { registered-- } },
  }
  const wrapper = mount(WidgetComposition, {
    global: { plugins: [createWidgetI18n('en')], provide: { [COMPOSITION_HOST as symbol]: host } },
    attachTo: document.body,
  })
  return { wrapper, host, registered: () => registered }
}

describe('WidgetComposition', () => {
  it('describes the graph on mount and shows the player and the layer rows', async () => {
    const { wrapper, host, registered } = render()
    await flushPromises()
    expect(registered()).toBe(1)
    expect(host.getPrompt).toHaveBeenCalled()
    expect(wrapper.get('[data-part=time]').text()).toContain('f0 / 89')
    const rows = wrapper.findAll('[data-part=heads] [data-path]').map((r) => r.text())
    expect(rows[0]).toContain('Title')
    expect(rows[1]).toContain('Back')
    expect(wrapper.get('[data-part=tl-info]').text()).toBe('3.00s · 30 fps')
    wrapper.unmount()
    expect(registered()).toBe(0)
  })

  it('opens the player and the playhead at the cover moment', async () => {
    const { wrapper } = render({ ...info, poster: { t: 1.5, url: '' } })
    await flushPromises()
    expect(wrapper.get('[data-part=time]').text()).toContain('f45 / 89')
    expect(wrapper.findComponent({ name: 'TimelinePanel' }).props('time')).toBe(1.5)
    wrapper.unmount()
  })

  it('selects a row from its head, steps frames and sets the play range from the keyboard', async () => {
    const { wrapper } = render()
    await flushPromises()
    await wrapper.findAll('[data-part=heads] [data-path]')[0].trigger('pointerdown', { button: 0 })
    expect(wrapper.get('[data-part=tl-info]').text()).toBe('Title: 1.00s → 2.00s (1.00s)')
    const tracks = wrapper.get('[data-part=tracks]')
    await tracks.trigger('keydown', { key: 'ArrowRight', shiftKey: true })
    await tracks.trigger('keydown', { key: 'i' })
    expect(wrapper.get('[data-part=time]').text()).toContain('f10 / 89')
    expect(wrapper.find('button[title="Clear the play range"]').attributes('disabled')).toBeUndefined()
    await tracks.trigger('keydown', { key: 'Escape' })
    expect(wrapper.get('[data-part=tl-info]').text()).toBe('3.00s · 30 fps')
    wrapper.unmount()
  })

  it('nudges the selected bar as one committed edit and routes undo to the host', async () => {
    const { wrapper, host } = render()
    await flushPromises()
    await wrapper.findAll('[data-part=heads] [data-path]')[0].trigger('pointerdown', { button: 0 })
    const tracks = wrapper.get('[data-part=tracks]')
    await tracks.trigger('keydown', { key: 'ArrowRight', altKey: true })
    await flushPromises()
    expect(host.apply).toHaveBeenCalledTimes(1)
    expect(vi.mocked(host.apply).mock.calls[0][0]).toMatchObject({ label: 'nudge Title', inputs: [{ node: '7', input: 'start', value: expect.closeTo(1 + 1 / 30) }] })
    await tracks.trigger('keydown', { key: 'z', ctrlKey: true })
    await tracks.trigger('keydown', { key: 'z', ctrlKey: true, shiftKey: true })
    expect(host.undo).toHaveBeenCalledTimes(1)
    expect(host.redo).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('toggles solo from a row and clears it from the chip', async () => {
    const { wrapper } = render()
    await flushPromises()
    await wrapper.findAll('[data-part=heads] button[aria-label^="Solo"]')[0].trigger('click')
    expect(wrapper.text()).toContain('Solo: Title')
    await wrapper.get('button[aria-label="Show all layers"]').trigger('click')
    expect(wrapper.text()).not.toContain('Solo: Title')
    wrapper.unmount()
  })
})
