export interface Choice { value: string; label?: string }

export function matching (all: Choice[], search: string): Choice[] {
  const words = search.toLowerCase().split(/\s+/)
  return all.filter((c) => words.every((w) => `${c.label ?? ''} ${c.value}`.toLowerCase().includes(w)))
}

export const splitList = (text: string) => text.split(',').map((s) => s.trim()).filter(Boolean)

export function toggled (text: string, value: string): string {
  const all = splitList(text)
  return (all.includes(value) ? all.filter((x) => x !== value) : [...all, value]).join(', ')
}

export function drivenNames (text: string, n: number): string[] {
  const all = text.split(',').map((s) => s.trim())
  return Array.from({ length: n }, (_, i) => all[i] ?? '')
}
