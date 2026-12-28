import { describe, expect, it } from 'vitest'

import { filmIds, partNames, renamed, socketName } from '../../src/core/filmIds'
import { around, hit, homeOf, placeBlock, type Rect } from '../../src/core/placeBlock'

describe('node names of a film on the page', () => {
  it('keeps the id a node carries, wherever it sits, and names the others by their number', () => {
    expect(filmIds([{ id: '12:7', known: 'title' }, { id: '2' }, { id: '12:15:9', known: 'dot' }])).toEqual({ '12:7': 'title', 2: '2', '12:15:9': 'dot' })
    expect(filmIds([{ id: '3' }, { id: '4', known: '3' }])).toEqual({ 3: '3_', 4: '3' })
  })

  it('leaves the id of a pasted node with the older one', () => {
    expect(filmIds([{ id: '30:41', known: 'title' }, { id: '102', known: 'dot' }, { id: '9', known: 'dot' }, { id: '8:40', known: 'title' }]))
      .toEqual({ 9: 'dot', '8:40': 'title', '30:41': '41', 102: '102' })
  })

  it('reads two hosts of one definition as two sets of nodes', () => {
    expect(filmIds([{ id: '20:7', known: 'title' }, { id: '5:7', known: 'title' }])).toEqual({ '5:7': 'title', '20:7': '20_7' })
  })

  it('tells parts with one title apart and keeps the path sign out of names', () => {
    expect(partNames(['Card', 'Card', 'a/b', 'Card 2', ' '])).toEqual(['Card', 'Card 2', 'a-b', 'Card 2 2', 'Subgraph'])
  })

  it('names a socket by the node on its other side', () => {
    expect([socketName('wire1', 0, 'layer'), socketName('42', 0, 'LAYER'), socketName('img', 1, 'MASK')]).toEqual(['wire1', 'layer 42', 'mask img'])
  })

  it('renames the links with the nodes', () => {
    const prompt = { 1: { class_type: 'A', inputs: { size: 2 } }, 2: { class_type: 'B', inputs: { a: ['1', 0], b: [7, 8] } } }
    expect(renamed(prompt, { 1: 'x', 2: 'y' })).toEqual({ x: { class_type: 'A', inputs: { size: 2 } }, y: { class_type: 'B', inputs: { a: ['x', 0], b: [7, 8] } } })
  })
})

describe('where new nodes go', () => {
  const group: Rect = [0, 0, 400, 300]
  const inside: Rect = [20, 60, 360, 200]

  it('extends the group of the node they are connected to', () => {
    expect(homeOf([[900, 0, 10, 10], inside], [group])).toBe(0)
    const { at, group: grown } = placeBlock([200, 100], [inside], [group], 0)
    expect(hit([...at, 200, 100], inside)).toBe(false)
    expect(around([group, [...at, 200, 100]])[3]).toBeLessThanOrEqual(grown![3])
  })

  it('goes beside the group when something is below it', () => {
    const below: Rect = [0, 310, 400, 300]
    const { at, group: grown } = placeBlock([200, 100], [inside], [group, below], 0)
    expect(hit(grown!, below)).toBe(false)
    expect(at[0]).toBeLessThan(0)
  })

  it('goes under everything when there is no group for them or no room around it', () => {
    expect(placeBlock([200, 100], [inside], [group], -1)).toEqual({ at: [0, 360], group: null })
    const walls: Rect[] = [[-900, -900, 3000, 880], [-900, 310, 3000, 300], [-900, 0, 890, 300], [410, 0, 900, 300]]
    expect(placeBlock([200, 100], [inside], [group, ...walls], 0)).toEqual({ at: [-900, 670], group: null })
  })
})
