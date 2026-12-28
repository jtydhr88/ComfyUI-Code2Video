export function inputPath (value: string): string {
  return value.trim().replace(/^input:/, '').replace(/ \[input\]$/, '')
}

export function fileRefs (value: string, many: boolean): string[] {
  return (many ? value.split(/[\n,]/) : [value]).map((s) => s.trim()).filter(Boolean)
}

export function withFile (value: string, ref: string, many: boolean): string {
  if (!many) return ref
  const refs = fileRefs(value, true)
  const kept = refs.filter((r) => inputPath(r) !== inputPath(ref))
  return (kept.length < refs.length ? kept : [...refs, ref]).join(', ')
}

export function accepts (accept: string, name: string): boolean {
  return accept.split(',').some((ext) => name.toLowerCase().endsWith(ext))
}
