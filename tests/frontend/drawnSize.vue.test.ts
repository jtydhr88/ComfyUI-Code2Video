import { afterEach, describe, expect, it } from 'vitest'

import { drawnSize } from '../../src/core/placeBlock'

function draw (id: string, height: number): void {
  const node = document.createElement('div')
  node.dataset.nodeId = id
  Object.defineProperty(node, 'offsetHeight', { value: height })
  document.body.append(node)
}

describe('the room a node takes', () => {
  afterEach(() => document.body.replaceChildren())

  it('is what the page draws where that is taller than its stored size', () => {
    draw('5', 352)
    draw('6', 90)
    expect(drawnSize(5, [270, 102], true)).toEqual([270, 322])
    expect(drawnSize('6', [270, 102], true)).toEqual([270, 102])
  })

  it('is the stored size where the page does not draw the node', () => {
    draw('5', 352)
    expect(drawnSize(5, [270, 102], false)).toEqual([270, 102])
    expect(drawnSize(7, [270, 102], true)).toEqual([270, 102])
  })
})
