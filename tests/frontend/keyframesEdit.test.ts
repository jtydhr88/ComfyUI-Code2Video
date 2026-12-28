import { describe, expect, it } from 'vitest'

import { approxBezier } from '../../src/core/easeEdit'
import { channelCount, dragHandle, frameKeys, graphValueAt, handlePoints } from '../../src/core/keyGraph'
import { type Key, sortKeys } from '../../src/core/keyframes'
import { dropKeyNotes, readKeyDoc, writeKeyDoc } from '../../src/core/keyNotes'

const COMMENTED = '# intro\n0: 0 easeOut # start\n\n# middle part\n1: 0.5; 1.5: 0.8 # pair\n2: 1\n# end'

describe('keyframe comments', () => {
  it('keeps comment lines and trailing comments when the keys are rewritten', () => {
    const doc = readKeyDoc(COMMENTED)
    expect(writeKeyDoc(doc)).toBe('# intro\n0: 0 easeOut # start\n\n# middle part\n1: 0.5\n1.5: 0.8 # pair\n2: 1\n# end')
    doc.keys[1].value = 0.6
    expect(writeKeyDoc(doc)).toContain('# middle part\n1: 0.6\n')
  })

  it('moves comments with their key when keys are re-sorted, and keeps the comments of a deleted key', () => {
    const doc = readKeyDoc(COMMENTED)
    doc.keys[0].t = 3
    doc.keys = sortKeys(doc.keys)
    expect(writeKeyDoc(doc)).toMatch(/2: 1\n# intro\n3: 0 easeOut # start\n# end$/)
    const again = readKeyDoc(COMMENTED)
    dropKeyNotes(again, [again.keys[1]])
    again.keys = again.keys.filter((_, i) => i !== 1)
    expect(writeKeyDoc(again)).toBe('# intro\n0: 0 easeOut # start\n\n# middle part\n1.5: 0.8 # pair\n2: 1\n# end')
  })

  it('leaves colour values alone and writes JSON text unchanged in shape', () => {
    expect(writeKeyDoc(readKeyDoc('0: #ff0000\n1: #00ff00 # green'))).toBe('0: #ff0000\n1: #00ff00 # green')
    expect(writeKeyDoc(readKeyDoc('[[0, 1], [1, 2, {"lut": [0, 0.5, 1]}]]')).startsWith('[')).toBe(true)
  })
})

describe('keyframe graph', () => {
  const keys: Key[] = [{ t: 0, value: [0, 10] }, { t: 2, value: [1, 20], easing: 'easeInQuad' }, { t: 3, value: [1, 30] }]

  it('counts channels and samples them', () => {
    expect(channelCount(keys)).toBe(2)
    expect(channelCount([{ t: 0, value: '#fff' }])).toBe(0)
    expect(graphValueAt(keys, 1, 1, 2, 'linear')).toBe(15)
    expect(graphValueAt(keys, 2.5, 1, 2, null)).toBe(22.5)
    const v = frameKeys(keys, 2, new Set([1]), null)
    expect(v.y0).toBeLessThan(10)
    expect(v.y1).toBeGreaterThan(30)
  })

  it('offers handles for every easing and turns a drag into a bezier', () => {
    expect(approxBezier('easeInOut')).toEqual({ bezier: [0.42, 0, 0.58, 1], exact: true })
    expect(approxBezier('easeInQuad')).toEqual({ bezier: [0.11, 0, 0.5, 0], exact: false })
    expect(approxBezier('steps(3)').exact).toBe(false)
    const bz = approxBezier(keys[1].easing).bezier
    expect(handlePoints(keys, 1, 1, 2, bz)).toEqual([2.11, 20, 2.5, 20])
    expect(dragHandle(keys, 1, 'h2', 1, 2, bz, 2.25, 29)).toEqual([0.11, 0, 0.25, 0.9])
  })
})
