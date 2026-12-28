type Values = Record<string, unknown>

const KEPT = new Set(['preset', 'seed', 'start', 'duration', 'emitter_layer'])

const TEXT: Record<string, (v: never) => string> = {
  gravity: (v: number[]) => `[${v.join(', ')}]`,
  colors: (v: string[]) => v.join(', '),
  bursts: (v: [number, number][]) => v.map(([t, n]) => `${t}: ${n}`).join('\n'),
}

export function presetValues (defaults: Values, preset: Values): Values {
  const own = Object.fromEntries(Object.entries(preset).map(([k, v]) => [k, TEXT[k]?.(v as never) ?? v]))
  return Object.fromEntries(Object.entries({ ...defaults, ...own }).filter(([k]) => !KEPT.has(k)))
}
