import { describe, expect, it } from 'vitest'
import { contoursToPoints, formatPoints, importPixels, parsePath, parsePoints, parseSvgSnippet, pointsToContours, serializePath } from '../../src/core/path'
import { addPoint, insertOnSegment, loadState, moveAnchor, moveHandle, removeSel, setMode, stateValue, toggleSmooth } from '../../src/core/pathEdit'
import { arcTable, cubicAt, motionProgress, nearestOnPath, pointAtProgress, segmentsOf } from '../../src/core/pathGeometry'

const EXAMPLE = 'M 0.1 0.8 C 0.3 0.05, 0.7 0.05, 0.9 0.8'

const sample = (d: string, n = 20) => segmentsOf(parsePath(d)).flatMap((s) => Array.from({ length: n + 1 }, (_, j) => cubicAt(s, j / n)))

describe('path data', () => {
  it('round-trips the documented example unchanged', () => {
    expect(serializePath(parsePath(EXAMPLE))).toBe(EXAMPLE)
  })
  it('writes straight segments as L and closed paths with Z', () => {
    expect(serializePath(parsePath('M0 0 L1 0 L1 1 z'))).toBe('M 0 0 L 1 0 L 1 1 Z')
    expect(serializePath(parsePath('M 0 0 H 0.5 V 0.5 h -0.25 v 0.1'))).toBe('M 0 0 L 0.5 0 L 0.5 0.5 L 0.25 0.5 L 0.25 0.6')
  })
  it('keeps a curved closing segment', () => {
    const d = 'M 0.2 0.5 C 0.2 0.2, 0.8 0.2, 0.8 0.5 C 0.8 0.8, 0.2 0.8, 0.2 0.5 Z'
    const c = parsePath(d)
    expect(c[0].anchors).toHaveLength(2)
    expect(c[0].closed).toBe(true)
    expect(serializePath(c)).toBe(d)
  })
  it('reads relative, smooth and quadratic commands as the runtime does', () => {
    const abs = sample('M 0.1 0.1 C 0.2 0 0.3 0 0.4 0.1 S 0.6 0.2 0.7 0.1 Q 0.8 0 0.9 0.1 T 1 0.3')
    const rel = sample('m 0.1 0.1 c 0.1 -0.1 0.2 -0.1 0.3 0 s 0.2 0.1 0.3 0 q 0.1 -0.1 0.2 0 t 0.1 0.2')
    abs.forEach((p, i) => { expect(p[0]).toBeCloseTo(rel[i][0], 9); expect(p[1]).toBeCloseTo(rel[i][1], 9) })
    const q = parsePath('M 0 0 Q 0.5 1 1 0')[0].anchors
    expect(q[0].o[0]).toBeCloseTo(1 / 3)
    expect(q[0].o[1]).toBeCloseTo(2 / 3)
  })
  it('turns arcs into cubics on the circle', () => {
    const pts = sample('M 0 0.5 A 0.5 0.5 0 0 1 1 0.5', 40)
    for (const [x, y] of pts) expect(Math.hypot(x - 0.5, y - 0.5)).toBeCloseTo(0.5, 3)
    expect(Math.min(...pts.map((p) => p[1]))).toBeCloseTo(0, 3)
  })
  it('scales arc radii by the canvas size like the renderer', () => {
    const pts = sample('M 0 0.5 A 0.5 0.5 0 0 1 1 0.5', 40)
    const wide = segmentsOf(parsePath('M 0 0.5 A 0.5 0.5 0 0 1 1 0.5', 16, 9)).flatMap((s) => [0, 0.5, 1].map((t) => cubicAt(s, t)))
    expect(Math.min(...wide.map((p) => p[1]))).toBeCloseTo(0, 3)
    expect(pts.length).toBeGreaterThan(0)
  })
  it('marks smooth anchors', () => {
    const c = parsePath('M 0 0 C 0 0.2, 0.3 0.5, 0.5 0.5 C 0.7 0.5, 1 0.2, 1 0')
    expect(c[0].anchors.map((a) => a.smooth)).toEqual([false, true, false])
  })
  it('rejects broken data', () => {
    expect(() => parsePath('0.1 0.2')).toThrow(/command/)
    expect(() => parsePath('M 0.1')).toThrow(/needs 2/)
  })
})

describe('points', () => {
  it('parses and formats JSON lists', () => {
    const text = '[[0.1, 0.8], [0.5, 0.2], [0.9, 0.8]]'
    expect(formatPoints(parsePoints(text))).toBe(text)
    expect(parsePoints('')).toEqual([])
    expect(() => parsePoints('[1, 2]')).toThrow(/\[\[x, y\]/)
  })
  it('converts points to the runtime Catmull-Rom cubics and back', () => {
    const pts: [number, number][] = [[0.1, 0.8], [0.5, 0.2], [0.9, 0.8]]
    const c = pointsToContours(pts, true, false)
    expect(serializePath(c)).toBe('M 0.1 0.8 C 0.1667 0.7, 0.3667 0.2, 0.5 0.2 C 0.6333 0.2, 0.8333 0.7, 0.9 0.8')
    expect(contoursToPoints(c)).toEqual(pts)
    expect(serializePath(pointsToContours(pts, false, true))).toBe('M 0.1 0.8 L 0.5 0.2 L 0.9 0.8 Z')
  })
  it('keeps the shape when switching points to bezier', () => {
    const { state } = loadState({ path: '', points: '[[0.1, 0.5], [0.4, 0.2], [0.7, 0.6], [0.9, 0.3]]', smooth: true, closed: true }, true)
    const before = arcTable(pointsToContours(state.pts, true, true), 1920, 1080)
    setMode(state, 'bezier')
    const v = stateValue(state)
    expect(v.points).toBe('')
    const after = arcTable(parsePath(v.path), 1920, 1080)
    expect(after.total).toBeCloseTo(before.total, 0)
    setMode(state, 'points')
    expect(stateValue(state).points).toBe('[[0.1, 0.5], [0.4, 0.2], [0.7, 0.6], [0.9, 0.3]]')
  })
})

describe('svg import', () => {
  it('reads d and the viewBox from a snippet', () => {
    const s = parseSvgSnippet('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><path fill="none" d="M192 864C576 54 1344 54 1728 864"/></svg>')
    expect(s.box).toEqual([0, 0, 1920, 1080])
    expect(serializePath(importPixels(s.d, s.box!))).toBe(EXAMPLE)
  })
  it('falls back to width and height, and takes plain path data', () => {
    expect(parseSvgSnippet('<svg width="400px" height="200"><path d=\'M0 0L400 200\'/></svg>').box).toEqual([0, 0, 400, 200])
    expect(parseSvgSnippet('M 10 10 L 20 20')).toEqual({ d: 'M 10 10 L 20 20', box: null })
    expect(serializePath(importPixels('M 110 60 l 100 50', [100, 50, 200, 100]))).toBe('M 0.05 0.1 L 0.55 0.6')
  })
})

describe('editing', () => {
  it('adds, moves, inserts and removes', () => {
    const { state } = loadState({ path: '', points: '', smooth: true, closed: false }, true)
    addPoint(state, [0.1, 0.1])
    addPoint(state, [0.9, 0.1])
    moveAnchor(state, { c: 0, k: 1 }, [0.9, 0.9])
    insertOnSegment(state, 0, 0, 0.5, [0.5, 0.5])
    expect(stateValue(state).points).toBe('[[0.1, 0.1], [0.5, 0.5], [0.9, 0.9]]')
    removeSel(state)
    expect(stateValue(state).points).toBe('[[0.1, 0.1], [0.9, 0.9]]')
  })
  it('splits a bezier segment without changing its shape', () => {
    const { state } = loadState({ path: EXAMPLE, points: '', smooth: true, closed: false }, true)
    expect(state.mode).toBe('bezier')
    const before = sample(EXAMPLE, 1000)
    const hit = nearestOnPath(state.contours, [0.5, 0.2], (p) => [p[0] * 100, p[1] * 100])!
    insertOnSegment(state, hit.c, hit.k, hit.t, hit.p)
    expect(state.contours[0].anchors).toHaveLength(3)
    const after = segmentsOf(state.contours).flatMap((s) => Array.from({ length: 51 }, (_, j) => cubicAt(s, j / 50)))
    for (const p of after) expect(Math.min(...before.map((b) => Math.hypot(b[0] - p[0], b[1] - p[1])))).toBeLessThan(0.01)
  })
  it('mirrors the other handle of a smooth point and toggles corners', () => {
    const { state } = loadState({ path: 'M 0 0 C 0 0.2, 0.3 0.5, 0.5 0.5 C 0.7 0.5, 1 0.2, 1 0', points: '', smooth: true, closed: false }, false)
    moveHandle(state, { c: 0, k: 1, which: 'o' }, [0.5, 0.7])
    const a = state.contours[0].anchors[1]
    expect(a.i[0]).toBeCloseTo(0.5)
    expect(a.i[1]).toBeCloseTo(0.3)
    toggleSmooth(state, { c: 0, k: 1 })
    expect(stateValue(state).path).toBe('M 0 0 C 0 0.2, 0.5 0.5, 0.5 0.5 C 0.5 0.5, 1 0.2, 1 0')
    toggleSmooth(state, { c: 0, k: 1 })
    expect(state.contours[0].anchors[1].smooth).toBe(true)
  })
  it('reports parse errors and keeps the value', () => {
    expect(loadState({ path: 'nope 1', points: '', smooth: true, closed: false }, true).error).toMatch(/command/)
  })
})

describe('motion marker', () => {
  it('walks the path at even speed with easing, offset and loop', () => {
    const tab = arcTable(parsePath('M 0 0.5 L 1 0.5'), 1920, 1080)
    const p = pointAtProgress(tab, motionProgress({ start: 1, duration: 2, easing: 'linear', offset: 0, loop: false }, 2), 1920, 1080)!
    expect(p[0]).toBeCloseTo(0.5)
    expect(motionProgress({ start: 0, duration: 2, easing: 'linear', offset: 0.75, loop: true }, 1)).toBeCloseTo(0.25)
    expect(motionProgress({ start: 0, duration: 2, easing: 'linear', offset: 0.75, loop: false }, 1)).toBe(1)
    expect(motionProgress({ start: 0, duration: 2, easing: 'easeIn', offset: 0, loop: false }, 1)).toBeLessThan(0.5)
  })
  it('measures across contours in pixels', () => {
    const tab = arcTable(parsePath('M 0 0 L 0.5 0 M 0 1 L 0 0.5'), 200, 100)
    expect(tab.total).toBeCloseTo(150)
    const p = pointAtProgress(tab, 0.9, 200, 100)!
    expect(p[0]).toBeCloseTo(0)
    expect(p[1]).toBeCloseTo(0.65)
  })
})
