import { chain, type ComfyNode, type Widget } from './app'

const PLACES = 6

type Numeric = { round?: number; precision?: number }

function decimals (v: number): number {
  const text = String(+v.toFixed(PLACES))
  return text.includes('e') ? PLACES : text.split('.')[1]?.length ?? 0
}

export function keepExact (node: ComfyNode): void {
  const def = (node.constructor as { nodeData?: { input?: Record<string, Record<string, [unknown, unknown?]> | undefined> } }).nodeData?.input ?? {}
  const floats = new Set(Object.values(def).flatMap((group) => Object.entries(group ?? {}).filter(([, [type]]) => type === 'FLOAT').map(([name]) => name)))
  const shows = (node.widgets ?? []).filter((w) => floats.has(w.name) && w.type === 'number').map((w) => exact(w))
  if (!shows.length) return
  const all = () => shows.forEach((show) => show())
  all()
  node.onConfigure = chain(node.onConfigure, all)
}

function exact (w: Widget): () => void {
  const options = w.options as Numeric
  const least = options.precision ?? 0
  options.round = 0
  const show = () => {
    const places = Math.max(least, decimals(Number(w.value)))
    if (options.precision !== places) options.precision = places
  }
  w.callback = chain(w.callback, () => {
    const v = Number(w.value), clean = +v.toFixed(PLACES)
    if (clean !== v) w.value = clean
    show()
  })
  return show
}
