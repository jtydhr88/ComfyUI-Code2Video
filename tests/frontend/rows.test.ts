import { describe, expect, it } from 'vitest'

import { type Codec, readRows, writeRows } from '../../src/core/rows'
import { readVector, writeVector } from '../../src/core/vector'

const PATH: Codec = { kind: 'lines', keys: ['t', 'x', 'y'], colon: true }
const STOPS: Codec = { kind: 'lines', keys: ['lon', 'lat'], tail: 'label' }

describe('lists keep the format they are stored in', () => {
  it.each<[string, Codec]>([
    ['0: 0.8, 0.85\n1: 0.5, 0.5\n2.5: 0.3, 0.4', PATH],
    ['0: 0.1, 0.2\n1: @0', PATH],
    ['[[0,0.8,0.85],[1,0.5,0.5]]', PATH],
    ['[{"t":0,"x":0.1,"y":0.2,"easing":"linear"}]', PATH],
    ['2.35, 48.86\n4.83, 45.76', { kind: 'lines', keys: ['lon', 'lat'] }],
    ['2.35, 48.86, Paris\n-4.8, 45.76, Saint-Malo 2', STOPS],
    ['0: 80\n1.5: 20', { kind: 'lines', keys: ['t', 'count'], colon: true }],
    ['0, 2.5, 4', { kind: 'numbers' }],
    ['[0,0.5,1]', { kind: 'numbers', json: true }],
    ['auto', { kind: 'numbers', keyword: 'auto' }],
    ['[{"t":1,"x":0.5,"y":0.5}]', { kind: 'numbers' }],
    ['#ffd166, rgba(1,2,3,0.5)', { kind: 'words' }],
    ['["#4cc9f0","#f72585"]', { kind: 'words', json: true }],
    ['[[0,1],[0.5,0.2]]', { kind: 'pairs', keys: ['position', 'width'] }],
    ['[{"name":"Lid","position":[0,0.3,0],"mine":1}]', { kind: 'objects' }],
    ['{"amount":{"type":"number","default":0.01}}', { kind: 'named' }],
    ['{"wght":650}', { kind: 'dict' }],
    ['', PATH],
  ])('%j', (text, codec) => {
    expect(writeRows(readRows(text, codec), codec, text)).toBe(text)
  })

  it('an empty list starts in the format the node expects', () => {
    expect(writeRows([{ value: 1 }], { kind: 'numbers', json: true }, '')).toBe('[1]')
    expect(writeRows([{ value: 1 }, { value: 2 }], { kind: 'numbers' }, '')).toBe('1, 2')
    expect(writeRows([{ value: 1 }], { kind: 'numbers', keyword: 'auto' }, 'auto')).toBe('1')
    expect(writeRows([], { kind: 'numbers', keyword: 'auto' }, '1')).toBe('auto')
  })

  it('says so when it cannot read the text', () => {
    expect(() => readRows('0: a, b', PATH)).toThrow()
    expect(() => readRows('[1,', { kind: 'numbers' })).toThrow()
  })
})

it('vectors keep their brackets, and other text is left alone', () => {
  expect(writeVector(readVector('0.45, 0.55', 2)!, '0.45, 0.55')).toBe('0.45, 0.55')
  expect(writeVector(readVector('[0.2, 0.2]', 2)!, '[0.2, 0.2]')).toBe('[0.2, 0.2]')
  expect(readVector('{{point}}', 2)).toBeNull()
  expect(readVector('', 2)).toBeNull()
  expect(readVector('1, 2, 3', 2)).toBeNull()
})
