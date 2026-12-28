import { describe, expect, it } from 'vitest'
import { easingFn, easingProblem, formatEasing, parseEasing } from '../../src/core/easing'
import { formatFill, parseFill } from '../../src/core/gradient'
import { formatKeys, parseKeys, valueAt } from '../../src/core/keyframes'
import { layerLabel,
  applyChanges, applyEditsToPrompt, applyReorderToPrompt, barEdits, buildModel, moveRange, reorderSlot, rulerTicks, snapCandidates, snapEdges, trimEndRange, trimStartRange,
} from '../../src/core/timeline'
import type { ApiPrompt, PreviewInfo } from '../../src/core/types'

describe('keyframes text', () => {
  it('parses the documented example', () => {
    const k = parseKeys('0: 0 easeOutCubic\n1.2s: 1\n2: [0.2, 0.8] bezier(0.4, 0, 0.2, 1)\n3: #ff8800')
    expect(k).toEqual([
      { t: 0, value: 0, easing: 'easeOutCubic' },
      { t: 1.2, value: 1 },
      { t: 2, value: [0.2, 0.8], easing: [0.4, 0, 0.2, 1] },
      { t: 3, value: '#ff8800' },
    ])
  })
  it('reads ; separators, comments, JSON forms and the default easing', () => {
    expect(parseKeys('# a comment\n0: 1; 2: 3 # trailing\n')).toEqual([{ t: 0, value: 1 }, { t: 2, value: 3 }])
    expect(parseKeys('[[0, 1, "easeIn"], [1, 2]]')).toEqual([{ t: 0, value: 1, easing: 'easeIn' }, { t: 1, value: 2 }])
    expect(parseKeys('{"kind": "keyframes", "params": {"keys": [{"t": 0, "value": 5}]}}')).toEqual([{ t: 0, value: 5 }])
    expect(parseKeys('0: 0\n1: 1\n2: 0', 'linear')).toEqual([{ t: 0, value: 0, easing: 'linear' }, { t: 1, value: 1, easing: 'linear' }, { t: 2, value: 0 }])
  })
  it('rejects bad input like the Python parser', () => {
    expect(() => parseKeys('')).toThrow(/no keys/)
    expect(() => parseKeys('1: 0\n0: 1')).toThrow(/must not decrease/)
    expect(() => parseKeys('x: 1')).toThrow(/bad time/)
    expect(() => parseKeys('1 2')).toThrow(/expected 'time: value'/)
    expect(() => parseKeys('0: 1 bezier(2, 0, 1, 1)')).toThrow(/within 0-1/)
  })
  it('round-trips through the formatter', () => {
    const src = [{ t: 0, value: 0, easing: 'easeInOutBack' }, { t: 0.5, value: [1, 2.5], easing: [0.1, -0.4, 0.2, 1.3] }, { t: 1, value: 'true' }, { t: 2, value: 'hello world', easing: 'steps(4, start)' }, { t: 3, value: { a: 1 } }]
    const text = formatKeys(src as never)
    expect(parseKeys(text)).toEqual(src)
  })
  it('falls back to the JSON form for lut easings', () => {
    const src = [{ t: 0, value: 0, easing: { lut: [0, 0.3, 1] } }, { t: 1, value: 1 }]
    expect(parseKeys(formatKeys(src as never))).toEqual(src)
  })
  it('evaluates values between keys', () => {
    const k = parseKeys('0: 0 linear\n1: 10 hold\n2: 20')
    expect(valueAt(k, 0.5)).toBeCloseTo(5)
    expect(valueAt(k, 1.5)).toBe(10)
    expect(valueAt(k, 3)).toBe(20)
    expect(valueAt(parseKeys('0: #000000\n1: #ffffff'), 0.5)).toBe('rgba(128,128,128,1)')
  })
})

describe('easing', () => {
  it('parses and formats the parametric forms', () => {
    expect(parseEasing('cubic-bezier(0.25, 0.1, 0.25, 1)')).toEqual([0.25, 0.1, 0.25, 1])
    expect(parseEasing('steps( 4 ,start )')).toBe('steps(4, start)')
    expect(parseEasing('spring(120,12)')).toBe('spring(120, 12)')
    expect(formatEasing([0.5, 0, 0.5, 1])).toBe('bezier(0.5, 0, 0.5, 1)')
    expect(easingProblem('nope')).toMatch(/unknown easing/)
  })
  it('matches the runtime curves at the ends', () => {
    for (const e of ['easeInOutCubic', 'easeOutBounce', 'easeInBack', 'spring(170, 12, 1)', 'steps(3)', [0.3, 1.4, 0.6, 1]] as const) {
      const f = easingFn(e as never)
      expect(f(0)).toBeCloseTo(0, 6)
      expect(f(1)).toBeCloseTo(1, 6)
    }
    expect(easingFn('steps(4)')(0.3)).toBe(0.25)
    expect(easingFn('easeInQuad')(0.5)).toBeCloseTo(0.25)
  })
})

describe('gradient fill', () => {
  it('round-trips the schema fill form', () => {
    const t = '{"type": "radial", "cx": 0.35, "cy": 0.35, "stops": [[0, "#ffffff"], [1, "#3a86ff"]]}'
    const f = parseFill(t)
    expect(f.kind).toBe('gradient')
    expect(JSON.parse(formatFill(f))).toEqual(JSON.parse(t))
    expect(parseFill('#ff0000')).toEqual({ kind: 'solid', color: '#ff0000' })
  })
})

const info: PreviewInfo = {
  id: 'x', width: 1280, height: 720, fps: 30, frames: 120, duration: 4, audio: false,
  native: { available: true, covered: true, uncovered: [], message: '' }, composition_node: '30',
  layers: [
    { path: '0', parent: null, depth: 0, kind: 'text', id: null, name: null, start: 0.9, end: 4, local_start: 0.9, duration: null, chain: [],
      source: { node: '15', class_type: 'C2V_TextLayer', derived_by: [], start: { node: '15', input: 'start', value: 0.9, offset: 0 }, duration: { node: '15', input: 'duration', value: null, auto: true, scale: null } } },
    { path: '1', parent: null, depth: 0, kind: 'group', id: null, name: 'g', start: 1, end: 3, local_start: 1, duration: 2, chain: [],
      source: { node: '40', class_type: 'C2V_Stagger', derived_by: [], start: { node: '40', input: 'start', value: 1, offset: 0 }, duration: { node: '40', input: 'duration', value: 2, auto: false, scale: 1 } } },
    { path: '1/0', parent: '1', depth: 1, kind: 'shape', id: null, name: null, start: 1.5, end: 2.5, local_start: 0.5, duration: 1, chain: [],
      source: { node: '41', class_type: 'C2V_ShapeLayer', derived_by: ['40'], start: { node: '41', input: 'start', value: 0.2, offset: 0.3 }, duration: { node: '41', input: 'duration', value: 0.5, auto: false, scale: 2 } } },
    { path: '2', parent: null, depth: 0, kind: 'sequence', id: null, name: null, start: 0, end: 4, local_start: 0, duration: null, chain: [], source: null },
    { path: '2/0', parent: '2', depth: 1, kind: 'image', id: null, name: null, start: 0, end: 2, local_start: 0, duration: 2, chain: [],
      source: { node: '50', class_type: 'C2V_ImageLayer', derived_by: [], start: { node: '50', input: 'start', value: 0, editable: false, why: 'a sequence places its scenes one after another' }, duration: { node: '50', input: 'duration', value: 2, auto: false, scale: 1 } } },
  ],
}

const names = { scene: (n: number) => `场景 ${n}`, audio: (n: number) => `音频 ${n}` }

describe('timeline maths', () => {
  const m = buildModel({ ...info, audio_tracks: [{ index: 0, start: 0, duration: 1, start_input: null, node: null }] }, names)
  const bar = (p: string) => m.bars.find((b) => b.path === p)!
  it('builds bars with lock and derived flags', () => {
    expect(bar('0').autoEnd).toBe(true)
    expect(bar('1/0').derived).toBe(true)
    expect(bar('2').canMove).toBe(false)
    expect(bar('2/0').canMove).toBe(false)
    expect(bar('2/0').canTrimEnd).toBe(true)
    expect(bar('2/0').locked).toMatch(/sequence/)
    expect(bar('1').children).toEqual(['1/0'])
  })
  it('names scenes and audio tracks with the given words', () => {
    expect(bar('2/0').label).toBe('场景 1')
    expect(m.audio[0].label).toBe('音频 1')
  })
  it('names a text layer by the words on screen', () => {
    const layer = { ...info.layers[0], name: null, id: 'lt_name', kind: 'text' }
    expect(layerLabel({ ...layer, text: 'Ada  Moreau' }, { text: '{{name}}' })).toBe('Ada Moreau')
    expect(layerLabel(layer, { text: 'Fixed' })).toBe('Fixed')
    expect(layerLabel({ ...layer, name: 'Name plate', text: 'Ada' }, null)).toBe('Name plate')
    expect(layerLabel({ ...layer, kind: 'shape' }, {})).toBe('lt_name')
  })
  it('names a layer by its node, and what opens a part by the part', () => {
    const at: Record<string, { title?: string; part: string }> = { a: { part: 'Card' }, b: { part: 'Card', title: 'Line' }, c: { part: 'Card' }, d: { part: 'Card/Name' } }
    const l = (path: string, parent: string | null, kind: string, node: string, text?: string) => ({ ...info.layers[0], path, parent, kind, name: null, id: null, text, source: { ...info.layers[0].source!, node } })
    const layers = [l('0', null, 'group', 'a'), l('0/0', '0', 'shape', 'b'), l('0/1', '0', 'group', 'c'), l('0/2', '0', 'text', 'd', 'Ada')]
    const named = buildModel({ ...info, composition: undefined, layers }, { ...names, node: (id) => at[id] })
    expect(named.bars.map((b) => b.label)).toEqual(['Card', 'Line', 'Text', 'Ada'])
  })
  it('writes the start minus the offset and the duration divided by the scale', () => {
    const b = bar('1/0')
    const ch = moveRange(b, 0.5, 30)
    expect(ch.start).toBeCloseTo(2)
    expect(barEdits(b, ch, 'move')).toEqual([{ node: '41', input: 'start', value: 0.7, before: 0.2 }])
    const tr = trimEndRange(b, 2.9, 30)
    expect(tr.end).toBeCloseTo(2.9)
    expect(barEdits(b, tr, 'end')).toEqual([{ node: '41', input: 'duration', value: 0.7, before: 0.5 }])
  })
  it('trims the start keeping the end and clamps to the parent and one frame', () => {
    const b = bar('0')
    const ch = trimStartRange(b, 1.5, 30)
    expect(barEdits(b, ch, 'start')).toEqual([
      { node: '15', input: 'start', value: 1.5, before: 0.9 },
      { node: '15', input: 'duration', value: 2.5, before: null },
    ])
    expect(trimStartRange(b, 10, 30).start).toBeCloseTo(4 - 1 / 30)
    expect(trimEndRange(bar('1/0'), 9, 30).end).toBe(3)
    expect(moveRange(bar('1/0'), -5, 30).start).toBe(1)
  })
  it('keeps auto-length layers running to the parent end when moved', () => {
    const ch = moveRange(bar('0'), 1, 30)
    expect(ch).toMatchObject({ start: 1.9, end: 4 })
    const next = applyChanges(m, [ch])
    expect(next.bars[0].autoEnd).toBe(true)
  })
  it('moves children with a moved group in the preview model', () => {
    const next = applyChanges(m, [moveRange(bar('1'), 0.5, 30)])
    expect(next.bars.find((b) => b.path === '1/0')!.start).toBeCloseTo(2)
  })
  it('snaps the nearest edge within the threshold', () => {
    const cand = snapCandidates(m, new Set(['0']), [1.23])
    expect(snapEdges([1.2], cand, 0.05)).toEqual({ delta: expect.closeTo(0.03, 6), guide: 1.23 })
    expect(snapEdges([1.4], cand, 0.05).guide).toBe(null)
    expect(snapEdges([2.46, 3.01], cand, 0.05).guide).toBe(3)
  })
  it('labels ruler ticks', () => {
    const t = rulerTicks(0, 4, 200, 30)
    expect(t.filter((x) => x.major).map((x) => x.label).slice(0, 3)).toEqual(['0s', '0.5s', '1s'])
    expect(rulerTicks(0, 0.5, 2000, 30).find((x) => x.major && x.t > 0)!.label).toMatch(/f$/)
    const beat = (n: number) => `beat ${n}`
    expect(rulerTicks(0, 4, 200, 30, 70, beat).filter((x) => x.major).map((x) => x.label).slice(0, 3)).toEqual(['beat 0', 'beat 0.5', 'beat 1'])
    expect(rulerTicks(0, 0.5, 2000, 30, 70, beat).filter((x) => x.major).map((x) => x.label).slice(0, 3)).toEqual(['beat 0', 'beat 0.1', 'beat 0.2'])
    expect(rulerTicks(60, 68, 100, 30, 70, beat).find((x) => x.major)!.label).toBe('beat 60')
  })
})

describe('prompt write-back', () => {
  const graph = (): ApiPrompt => ({
    '15': { class_type: 'C2V_TextLayer', inputs: { text: 'hi', start: 0.9 } },
    '30': { class_type: 'C2V_Composition', inputs: { 'layers.layer0': ['1', 0], 'layers.layer1': ['2', 0], 'layers.layer2': ['3', 0], width: 1280 } },
  })
  it('applies input edits', () => {
    const prompt = graph()
    applyEditsToPrompt(prompt, { label: 'move', inputs: [{ node: '15', input: 'start', value: 1.5 }, { node: '15', input: 'duration', value: 2 }] })
    expect(prompt['15'].inputs).toEqual({ text: 'hi', start: 1.5, duration: 2 })
  })
  it('reorders autogrow inputs', () => {
    const prompt = graph()
    const model = buildModel({ ...info, layers: info.layers.filter((l) => !l.parent) }, names)
    const slot = reorderSlot(prompt, model, null)!
    expect(slot).toEqual({ node: '30', group: 'layers', keys: ['layers.layer0', 'layers.layer1', 'layers.layer2'] })
    applyReorderToPrompt(prompt, slot, [2, 0, 1])
    expect(prompt['30'].inputs).toMatchObject({ 'layers.layer0': ['3', 0], 'layers.layer1': ['1', 0], 'layers.layer2': ['2', 0] })
  })
})
