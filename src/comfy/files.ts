import { api } from './app'

export async function inputFiles (kind: string): Promise<string[]> {
  const r = await api.fetchApi(`/code2video/files?kind=${kind}`)
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  return (await r.json()).files
}

export async function uploadFile (file: File, folder: string): Promise<string> {
  const body = new FormData()
  body.append('image', file)
  body.append('subfolder', folder)
  const r = await api.fetchApi('/upload/image', { method: 'POST', body, timeoutMs: null })
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  const { name, subfolder } = await r.json()
  return subfolder ? `${subfolder}/${name}` : name
}

export function thumbnailUrl (path: string): string {
  const at = path.lastIndexOf('/')
  const q = new URLSearchParams({ filename: path.slice(at + 1), subfolder: path.slice(0, Math.max(at, 0)), type: 'input', preview: 'webp;50' })
  return api.apiURL(`/view?${q}`)
}
