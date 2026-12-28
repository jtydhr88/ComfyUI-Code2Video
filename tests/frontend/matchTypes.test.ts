import { expect, it, vi } from 'vitest'

const { core, ext } = vi.hoisted(() => ({ core: {} as Record<string, unknown>, ext: {} as Record<string, () => void> }))
vi.mock('../../src/comfy/app', () => ({
  app: Object.assign(core, { registerExtension: (e: object) => Object.assign(ext, e) }),
  api: { api_base: '' },
}))
vi.mock('../../src/comfy/vueWidgets', () => ({ customWidgets: () => ({}) }))
vi.mock('../../src/comfy/widgetApp', () => ({ widgetApp: () => ({}) }))
vi.mock('../../src/comfy/composition', () => ({ refreshCompositions: () => {} }))
vi.mock('../../src/comfy/filmPage', () => ({ listenForFilms: () => {} }))

import '../../src/comfy/main'

function node (comfyClass: string, linked: string[]) {
  const inputs = ['target', 'track', 'x'].map((name) => ({ name, type: '*' }))
  return {
    comfyClass, inputs, outputs: [{ name: 'target', type: '*' }], comfyDynamic: { matchType: { target: { target: '*', track: '*' } } },
    getInputLink: (i: number) => (linked.includes(inputs[i].name) ? { origin_id: 1, origin_slot: 0 } : null),
    onConnectionsChange: vi.fn(),
  }
}

it('settles the types of matched inputs before the first undo state is taken', () => {
  const top = node('C2V_Transform', ['target', 'x']), inner = node('C2V_Animate', ['track'])
  const free = node('C2V_Transform', []), other = node('ComfySwitchNode', ['target'])
  core.rootGraph = { nodes: [top, free, other].map((n) => ({ ...n, isSubgraphNode: () => false, pos: [0, 0], size: [10, 10] })), subgraphs: new Map([['s', { nodes: [inner] }]]) }
  ext.afterConfigureGraph()
  expect(top.onConnectionsChange.mock.calls.map((c) => c.slice(0, 3))).toEqual([[1, 0, true]])
  expect(inner.onConnectionsChange.mock.calls.map((c) => c.slice(0, 3))).toEqual([[1, 1, true]])
  expect(free.onConnectionsChange).not.toHaveBeenCalled()
  expect(other.onConnectionsChange).not.toHaveBeenCalled()
})
