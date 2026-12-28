const NUM = /-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?/g

export function readVector (text: string, n: number): number[] | null {
  const t = text.trim()
  if (!/^\[?[\d\s,;.eE+-]*\]?$/.test(t)) return null
  const v = (t.match(NUM) ?? []).map(Number)
  return v.length && v.length <= n ? v : null
}

export function writeVector (v: number[], like: string): string {
  return like.trim().startsWith('[') ? `[${v.join(', ')}]` : v.join(', ')
}

export function numbersIn (text: string): number[] {
  return (text.match(NUM) ?? []).map(Number)
}
