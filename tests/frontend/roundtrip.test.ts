import { spawnSync } from 'node:child_process'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { EASINGS } from '../../src/core/easing'
import { formatKeys, type Key, parseKeys } from '../../src/core/keyframes'
import { readKeyDoc, writeKeyDoc } from '../../src/core/keyNotes'

const PY = process.env.C2V_PYTHON || 'python'
const SCRIPT = resolve(__dirname, 'keyframes_roundtrip.py')

function rng (seed: number) {
  let s = seed >>> 0
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32)
}

function randomKeys (r: () => number): Key[] {
  const n = 1 + Math.floor(r() * 6)
  const kind = Math.floor(r() * 5)
  let t = Math.round(r() * 100) / 100
  const keys: Key[] = []
  for (let i = 0; i < n; i++) {
    const num = () => Math.round((r() * 20 - 10) * 1000) / 1000
    const value = kind === 0 ? num() : kind === 1 ? [num(), num()] : kind === 2
      ? '#' + Math.floor(r() * 0xffffff).toString(16).padStart(6, '0')
      : kind === 3 ? ['in', 'out', 'hello world', 'a-b', 'true', 'null', '3'][Math.floor(r() * 7)] : { x: num(), on: r() > 0.5 }
    const k: Key = { t, value }
    const e = Math.floor(r() * 6)
    if (i < n - 1 && e > 0) {
      k.easing = e === 1 ? EASINGS[Math.floor(r() * EASINGS.length)]
        : e === 2 ? [Math.round(r() * 1000) / 1000, Math.round((r() * 3 - 1) * 1000) / 1000, Math.round(r() * 1000) / 1000, Math.round((r() * 3 - 1) * 1000) / 1000]
          : e === 3 ? `steps(${1 + Math.floor(r() * 9)}${r() > 0.5 ? ', start' : ''})`
            : e === 4 ? `spring(${Math.round(r() * 300 + 1)}, ${Math.round(r() * 30)}, ${Math.round(r() * 30 + 1) / 10})` : { lut: [0, Math.round(r() * 100) / 100, 1] }
    }
    keys.push(k)
    t = Math.round((t + r() * 2) * 1000) / 1000
  }
  return keys
}

const HAND = [
  '0: 0 easeOutCubic\n1.2s: 1\n2: [0.2, 0.8] bezier(0.4, 0, 0.2, 1)\n3: #ff8800',
  '0: 1; 0.5: 2 easeIn; 1: 3',
  '# comment\n0: 0\n1: 1 # trailing comment',
  '0: linear\n1: linear easeIn\n2: "quoted easeIn"',
  '0: [0, 1, 2] cubic-bezier(.2,.8,.2,1)\n.5: [1, 1, 1]',
  '[[0, 1, "easeIn"], [1, {"a": 2}]]',
  '0: rgba(255, 0, 0, 0.5)\n1: hsl(120, 50%, 50%)',
  '1: 0\n0: 1',
  '0 1',
  '0: 1 steps(0)',
  '-1: 0\n1s: 1 spring(120, 12)',
]

function pyParse (texts: string[]): { keys?: Key[]; formatted?: string; error?: string }[] {
  const r = spawnSync(PY, ['-I', SCRIPT], { input: JSON.stringify(texts), encoding: 'utf-8', maxBuffer: 64 << 20 })
  if (r.status !== 0) throw new Error(`python failed: ${r.stderr}`)
  return JSON.parse(r.stdout)
}

const norm = (k: unknown) => JSON.parse(JSON.stringify(k))

describe('keyframe text against code2video/schema/keyframes.py', () => {
  it('reads every text the same way and formats into text Python reads back the same', () => {
    const r = rng(20261219)
    const generated = Array.from({ length: 400 }, () => randomKeys(r))
    const texts = [...HAND, ...generated.map(formatKeys)]
    const py = pyParse(texts)
    let errors = 0
    texts.forEach((text, i) => {
      let ts: Key[] | null = null, terr: string | null = null
      try { ts = parseKeys(text) } catch (e) { terr = (e as Error).message }
      const p = py[i]
      if (p.error !== undefined) {
        errors++
        expect(terr, `TS accepted what Python rejects (${p.error}): ${text}`).not.toBeNull()
        return
      }
      expect(terr, `TS rejected what Python accepts: ${text}`).toBeNull()
      expect(norm(ts), text).toEqual(norm(p.keys))
      if (!JSON.stringify(p.keys).includes('"lut"')) expect(norm(parseKeys(p.formatted!)), `TS reads Python's formatting: ${p.formatted}`).toEqual(norm(ts))
      if (i >= HAND.length) expect(norm(p.keys)).toEqual(norm(generated[i - HAND.length]))
    })
    expect(errors).toBe(3)
  })

  it('reads the commented text the editor writes the same as the keys it holds', () => {
    const texts = ['# a\n0: 0 easeOut # one\n\n# b\n1: [1, 2]; 1.5: [2, 3] # pair\n2: 1\n# end', '0: #ff0000 # red\n1: #00ff00\n# tail']
    const written = texts.map((t) => writeKeyDoc(readKeyDoc(t)))
    pyParse(written).forEach((p, i) => expect(norm(p.keys), written[i]).toEqual(norm(readKeyDoc(texts[i]).keys)))
  })
})
