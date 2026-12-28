import { describe, expect, it } from 'vitest'

import { buildModel } from '../../src/core/timeline'
import { fitView, followView, hitTest, layoutRows, markersOf, mergeEdits, moveSet, rangeWithEdge, reorderOrder, ROW, selectInBox, zoomView } from '../../src/core/timelineView'
import type { PreviewInfo } from '../../src/core/types'
import { envelope, envelopeAt, envelopeSpan } from '../../src/core/waveform'

const layer = (path: string, start: number, end: number, node: string, parent: string | null = null) => ({
  path, parent, depth: parent ? 1 : 0, kind: 'text', id: null, name: `L${path}`, start, end, local_start: start, duration: end - start, chain: [],
  source: { node, class_type: 'C2V_TextLayer', derived_by: [], start: { node, input: 'start', value: start, offset: 0 }, duration: { node, input: 'duration', value: end - start } },
})

const info: PreviewInfo = {
  id: 'x', width: 1920, height: 1080, fps: 30, frames: 120, duration: 4, audio: true,
  layers: [layer('0', 0, 4, '1'), layer('1', 1, 2, '2'), layer('1/0', 1, 1.5, '3', '1')],
  audio_tracks: [{ index: 0, node: '9', src: 'input:a.wav', start: 0.5, duration: 1, loop: false, start_input: { node: '9', input: 'start', value: 0.5 } }],
  native: { available: true, covered: true, uncovered: [], message: '' },
}

describe('timeline view', () => {
  const m = buildModel(info, { scene: String, audio: String })

  it('lays out bars top layer first, children under their parent, then the mix and the tracks', () => {
    const rows = layoutRows(m, new Set(), false)
    expect(rows.map((r) => r.bar?.path ?? r.type)).toEqual(['1', '1/0', '0', 'mix', 'audio'])
    expect(layoutRows(m, new Set(['1']), false).map((r) => r.bar?.path ?? r.type)).toEqual(['1', '0', 'mix', 'audio'])
  })

  it('hits the move part, the trim edges and audio bars', () => {
    const rows = layoutRows(m, new Set(), false)
    const X = (t: number) => t * 100
    expect(hitTest(rows, X, 24, 0, 150, 24 + ROW / 2)).toMatchObject({ part: 'move', bar: { path: '1' } })
    expect(hitTest(rows, X, 24, 0, 101, 24 + ROW / 2)?.part).toBe('start')
    expect(hitTest(rows, X, 24, 0, 199, 24 + ROW / 2)?.part).toBe('end')
    expect(hitTest(rows, X, 24, 0, 100, 10)).toBeNull()
    const a = rows.find((r) => r.type === 'audio')!
    expect(hitTest(rows, X, 24, 0, 100, 24 + a.y + 2)?.audio?.index).toBe(0)
  })

  it('fits, zooms around a time and follows the playhead', () => {
    const v = fitView(4)
    expect(v.t0).toBeCloseTo(-0.08)
    const z = zoomView(v, 2, 0.5, 30, 4)
    expect(z.t1 - z.t0).toBeCloseTo((v.t1 - v.t0) / 2)
    expect((2 - z.t0) / (z.t1 - z.t0)).toBeCloseTo((2 - v.t0) / (v.t1 - v.t0))
    expect(followView({ t0: 0, t1: 1 }, 3)).toEqual({ t0: 2.9, t1: 3.9 })
  })

  it('sets play range edges and keeps them ordered', () => {
    expect(rangeWithEdge(null, 0, 1, 4)).toEqual([1, 4])
    expect(rangeWithEdge([1, 4], 1, 2, 4)).toEqual([1, 2])
    expect(rangeWithEdge([1, 2], 0, 3, 4)).toEqual([3, 4])
  })

  it('reorders siblings and finds markers, box selection, move sets and merged edits', () => {
    expect(reorderOrder(['0', '1', '2'], '0', '2', false)).toEqual([1, 2, 0])
    expect(reorderOrder(['0', '1', '2'], '0', '0', true)).toBeNull()
    expect(markersOf({ 1: { class_type: 'X', inputs: { times: '[0.5, 1, "a"]' } }, 2: { class_type: 'Y', inputs: { times: 'nope' } } })).toEqual([{ t: 0.5, kind: 'beat' }, { t: 1, kind: 'beat' }])
    const rows = layoutRows(m, new Set(), false)
    expect(selectInBox(rows, 24, 0, 1.2, 1.3, 24, 24 + ROW * 2 - 1)).toEqual(['1', '1/0'])
    const parent = m.bars.find((b) => b.path === '1')!
    expect(moveSet(m, new Set(['1', '1/0']), parent).map((b) => b.path)).toEqual(['1'])
    expect(mergeEdits([{ node: '1', input: 'start', value: 1 }, { node: '1', input: 'start', value: 2 }])).toEqual([{ node: '1', input: 'start', value: 2 }])
  })
})

describe('waveform envelope', () => {
  it('keeps min and max per block and reads a time span', () => {
    const s = new Float32Array(48000)
    s[24000] = 0.8
    s[24001] = -0.5
    const env = envelope([s], 48000, 100)
    expect(envelopeSpan(env)).toBeCloseTo(1)
    expect(envelopeAt(env, 0.49, 0.51)).toEqual([-0.5, expect.closeTo(0.8)])
    expect(envelopeAt(env, 0, 0.2)).toEqual([0, 0])
  })
})
