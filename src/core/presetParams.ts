export function dropOldParams (text: string, own: string[]): string {
  try {
    const given = Object.entries(JSON.parse(text || '{}') as Record<string, unknown>)
    const kept = given.filter(([k]) => own.includes(k))
    return kept.length === given.length ? text : JSON.stringify(Object.fromEntries(kept))
  } catch {
    return text
  }
}
