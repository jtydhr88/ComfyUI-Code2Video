import { describe, expect, it } from 'vitest'

import { colorToHsva, hsvaToText, opaqueHex, rgbaToHsva } from '../../src/core/color'
import { addStop, moveStop, removeStop, resortStops, reverseStops, withKind } from '../../src/core/fillEdit'
import { formatFill, type Gradient, parseFill } from '../../src/core/gradient'
import { scrubClamp, scrubFormat, scrubStep } from '../../src/core/scrub'

const G: Gradient = { type: 'linear', angle: 90, cx: 0.5, cy: 0.5, stops: [{ offset: 0, color: '#ff0000' }, { offset: 1, color: '#0000ff' }] }

describe('colour', () => {
  it('round-trips hex through hsva', () => {
    for (const c of ['#ff0000', '#00ff00', '#123456', '#ffffff80']) expect(hsvaToText(colorToHsva(c))).toBe(c)
    expect(rgbaToHsva([255, 0, 0, 1])).toEqual({ h: 0, s: 100, v: 100, a: 1 })
    expect(opaqueHex(colorToHsva('#11223380'))).toBe('#112233')
  })

  it('keeps hue and saturation through black and grey', () => {
    const red = colorToHsva('#ff0000')
    expect(colorToHsva('#000000', red).h).toBe(0)
    expect(colorToHsva('#000000', { ...red, h: 200 }).h).toBe(200)
  })
})

describe('fill editing', () => {
  it('switches solid to a gradient from its colour and back to the first stop', () => {
    const g = withKind(parseFill('#336699'), 'radial')
    expect(g.kind === 'gradient' && g.gradient.stops[0].color).toBe('#336699')
    expect(withKind(g, 'solid')).toEqual({ kind: 'solid', color: '#336699' })
    const conic = withKind({ kind: 'gradient', gradient: { ...G, angle: 180 }, extra: {} }, 'conic')
    expect(conic.kind === 'gradient' && conic.gradient.angle).toBe(0)
  })

  it('adds a stop with the colour there, removes down to two, resorts', () => {
    const a = addStop(G, 0.5)
    expect(a.index).toBe(1)
    expect(a.gradient.stops[1].color).toBe('#800080')
    expect(removeStop(G, 0).gradient).toBe(G)
    expect(removeStop(a.gradient, 1).gradient.stops).toHaveLength(2)
    const moved = moveStop(a.gradient, 0, 0.9)
    expect(resortStops(moved, 0)).toEqual({ gradient: { ...moved, stops: [moved.stops[1], moved.stops[0], moved.stops[2]] }, index: 1 })
    expect(reverseStops(G).stops.map((s) => s.color)).toEqual(['#0000ff', '#ff0000'])
  })

  it('writes the gradient JSON the backend reads, keeping unknown keys', () => {
    const f = parseFill('{"type": "linear", "angle": 90, "stops": [[0, "#fff"], [1, "#000"]], "spread": "repeat"}')
    expect(formatFill(f)).toBe('{"type": "linear", "angle": 90, "stops": [[0, "#fff"], [1, "#000"]], "spread": "repeat"}')
  })
})

describe('scrub numbers', () => {
  it('clamps, formats and steps with modifiers', () => {
    expect(scrubClamp(120, { min: 0, max: 100 })).toBe(100)
    expect(scrubFormat(0.123456, { step: 0.01 })).toBe('0.123456')
    expect(scrubStep({ step: 1 }, { shiftKey: true, altKey: false })).toBe(10)
    expect(scrubStep({ step: 1 }, { shiftKey: false, altKey: true })).toBe(0.1)
  })
})
