export type Rect = [x: number, y: number, w: number, h: number]

const GAP = 30
export const PAD = 20
export const TITLE = 46
export const NODE_TITLE = 30
const APART = 60

export function drawnSize (id: string | number, size: [number, number], shown: boolean): [number, number] {
  const node = shown ? document.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(String(id))}"]`) : null
  return node ? [size[0], Math.max(size[1], node.offsetHeight - NODE_TITLE)] : size
}

export const hit = (a: Rect, b: Rect) => a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3]

export function around (rects: Rect[]): Rect {
  const x = Math.min(...rects.map((r) => r[0])), y = Math.min(...rects.map((r) => r[1]))
  return [x, y, Math.max(...rects.map((r) => r[0] + r[2])) - x, Math.max(...rects.map((r) => r[1] + r[3])) - y]
}

const holds = (g: Rect, r: Rect) => r[0] >= g[0] && r[1] >= g[1] && r[0] + r[2] <= g[0] + g[2] && r[1] + r[3] <= g[1] + g[3]

export function homeOf (near: Rect[], groups: Rect[]): number {
  for (const n of near) {
    const inside = groups.map((g, i) => ({ g, i })).filter(({ g }) => holds(g, n)).sort((a, b) => a.g[2] * a.g[3] - b.g[2] * b.g[3])
    if (inside.length) return inside[0].i
  }
  return -1
}

export function placeBlock (size: [number, number], nodes: Rect[], groups: Rect[], home: number): { at: [number, number]; group: Rect | null } {
  const [w, h] = size
  if (home >= 0) {
    const g = groups[home]
    const others = [...nodes.filter((r) => !holds(g, r)), ...groups.filter((o, i) => i !== home && !holds(o, g) && !holds(g, o))]
    const inside = nodes.filter((r) => holds(g, r))
    const spots: [number, number][] = [
      [g[0] + PAD, around(inside.length ? inside : [g])[1] + around(inside.length ? inside : [g])[3] + GAP],
      [g[0] - w - GAP, g[1] + TITLE],
      [g[0] + g[2] + GAP - PAD, g[1] + TITLE],
      [g[0] + PAD, g[1] - h - GAP + TITLE],
    ]
    for (const at of spots) {
      const block: Rect = [at[0], at[1], w, h]
      const grown = around([g, [at[0] - PAD, at[1] - (at[1] < g[1] + TITLE ? TITLE : 0), w + 2 * PAD, h + PAD + (at[1] < g[1] + TITLE ? TITLE : 0)]])
      if (!others.some((r) => hit(r, grown)) && !inside.some((r) => hit(r, block))) return { at, group: grown }
    }
  }
  if (!nodes.length && !groups.length) return { at: [0, 0], group: null }
  const all = around([...nodes, ...groups])
  return { at: [all[0], all[1] + all[3] + APART], group: null }
}
