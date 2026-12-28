import type { ApiPrompt, PreviewInfo } from '../core/types'

export class PreviewError extends Error {
  constructor (public status: number, public code: string, message: string, public data: Record<string, unknown> = {}) {
    super(message)
  }
}

export interface FrameParams {
  f?: number
  t?: number
  max_side?: number
  scale?: number
  w?: number
  h?: number
  fmt?: 'jpeg' | 'webp' | 'png'
  q?: number
  alpha?: boolean
  solo?: string | null
  draft?: boolean
  fallback?: 'chrome'
  channel?: string
}

export interface FrameHeader {
  type: 'frame'
  mode: 'seek' | 'play'
  seq: number
  id: string
  f: number
  t: number
  w: number
  h: number
  fmt: string
  dropped?: number
}

export interface PreviewApi {
  apiURL: (route: string) => string
  fetchApi: (route: string, init?: RequestInit) => Promise<Response>
}

const ROOT = '/code2video'

function query (p: Record<string, unknown>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) {
    if (v === undefined || v === null || v === false) continue
    q.set(k, v === true ? '1' : String(v))
  }
  return q.toString()
}

export class PreviewClient {
  constructor (private api: PreviewApi) {}

  private async json<T> (path: string, init?: RequestInit): Promise<T> {
    const r = await this.api.fetchApi(ROOT + path, init)
    let body: Record<string, unknown> = {}
    try { body = await r.json() } catch {}
    if (!r.ok) throw new PreviewError(r.status, String(body.error ?? 'http_' + r.status), String(body.message ?? r.statusText), body)
    return body as T
  }

  private post<T> (path: string, body: unknown): Promise<T> {
    return this.json<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  }

  describe (prompt: ApiPrompt, node?: string | null, extra: { values?: Record<string, unknown>; canvas?: Record<string, unknown> } = {}): Promise<PreviewInfo> {
    return this.post('/describe', { prompt, node: node ?? undefined, ...extra })
  }

  session (composition: Record<string, unknown>, values?: Record<string, unknown>): Promise<PreviewInfo> {
    return this.post('/preview/session', { composition, values })
  }

  info (id: string): Promise<PreviewInfo> {
    return this.json(`/preview/${id}`)
  }

  private frameRoute (id: string, p: FrameParams): string {
    const { solo, alpha, draft, ...rest } = p
    return `${ROOT}/preview/${id}/frame?${query({ ...rest, solo: solo ?? undefined, alpha: alpha ? 1 : undefined, draft: draft ? 1 : undefined })}`
  }

  frameUrl (id: string, p: FrameParams = {}): string {
    return this.api.apiURL(this.frameRoute(id, p))
  }

  async frame (id: string, p: FrameParams = {}, signal?: AbortSignal): Promise<Blob> {
    const r = await this.api.fetchApi(this.frameRoute(id, p), { signal })
    if (!r.ok) {
      let body: Record<string, unknown> = {}
      try { body = await r.json() } catch {}
      throw new PreviewError(r.status, String(body.error ?? 'http_' + r.status), String(body.message ?? r.statusText), body)
    }
    return r.blob()
  }

  filmstripUrl (id: string, p: { n?: number; h?: number; from?: number; to?: number; q?: number } = {}): string {
    return this.api.apiURL(`${ROOT}/preview/${id}/filmstrip?${query(p)}`)
  }

  audioUrl (id: string, fmt: 'wav' | 'opus' = 'wav'): string {
    return this.api.apiURL(`${ROOT}/preview/${id}/audio?fmt=${fmt}`)
  }

  async audio (id: string, track?: number): Promise<ArrayBuffer> {
    return (await this.api.fetchApi(`${ROOT}/preview/${id}/audio?${query({ fmt: 'wav', track })}`)).arrayBuffer()
  }

  catalogue (nodes = false): Promise<Record<string, unknown>> {
    return this.json(`/catalogue${nodes ? '?nodes=1' : ''}`)
  }

  stream (): PreviewStream {
    return new PreviewStream(this.api.apiURL(`${ROOT}/preview/ws`))
  }
}

type FrameHandler = (head: FrameHeader, blob: Blob) => void

export class PreviewStream {
  private ws: WebSocket | null = null
  private opening: Promise<WebSocket> | null = null
  private seq = 0
  private shownSeek = -1
  private playSeq: number | null = null
  private closed = false
  onFrame: FrameHandler = () => {}
  onError: (e: { seq?: number; error: string; message: string; [k: string]: unknown }) => void = () => {}
  onEnded: (e: { seq: number; dropped: number }) => void = () => {}

  constructor (private route: string) {}

  private url (): string {
    const u = new URL(this.route, location.href)
    u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'
    return u.href
  }

  private connect (): Promise<WebSocket> {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) return Promise.resolve(this.ws)
    if (this.opening) return this.opening
    this.opening = new Promise((resolve, reject) => {
      const ws = new WebSocket(this.url())
      ws.binaryType = 'arraybuffer'
      ws.onopen = () => { this.ws = ws; this.opening = null; resolve(ws) }
      ws.onerror = () => { this.opening = null; reject(new Error('preview WebSocket failed')) }
      ws.onclose = () => { if (this.ws === ws) this.ws = null; this.opening = null }
      ws.onmessage = (ev) => this.message(ev)
    })
    return this.opening
  }

  private message (ev: MessageEvent): void {
    if (typeof ev.data === 'string') {
      const m = JSON.parse(ev.data)
      if (m.type === 'error') this.onError(m)
      else if (m.type === 'ended' && m.seq === this.playSeq) this.onEnded(m)
      return
    }
    const buf = ev.data as ArrayBuffer
    const n = new DataView(buf).getUint32(0)
    const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))) as FrameHeader
    const blob = new Blob([new Uint8Array(buf, 4 + n)], { type: `image/${head.fmt}` })
    if (head.mode === 'play') {
      this.ws?.send(JSON.stringify({ op: 'ack', seq: head.seq }))
      if (head.seq !== this.playSeq) return
    } else {
      if (head.seq < this.shownSeek) return
      this.shownSeek = head.seq
    }
    this.onFrame(head, blob)
  }

  async seek (id: string, f: number, p: FrameParams = {}): Promise<number> {
    if (this.closed) return -1
    const ws = await this.connect()
    const seq = ++this.seq
    this.playSeq = null
    ws.send(JSON.stringify({ op: 'seek', id, f, seq, ...frameFields(p) }))
    return seq
  }

  async play (id: string, from: number, to: number | undefined, p: FrameParams = {}, opts: { rate?: number; ahead?: number; window?: number } = {}): Promise<number> {
    if (this.closed) return -1
    const ws = await this.connect()
    const seq = ++this.seq
    this.playSeq = seq
    ws.send(JSON.stringify({ op: 'play', id, from, to, seq, ahead: opts.ahead ?? 0.5, rate: opts.rate ?? 1, window: opts.window ?? 3, ...frameFields(p) }))
    return seq
  }

  stop (): void {
    if (this.playSeq !== null && this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ op: 'stop' }))
    this.playSeq = null
  }

  get playing (): number | null { return this.playSeq }

  close (): void {
    this.closed = true
    this.stop()
    this.ws?.close()
    this.ws = null
  }
}

function frameFields (p: FrameParams): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const k of ['max_side', 'scale', 'w', 'h', 'fmt', 'q', 'solo'] as const) if (p[k] !== undefined && p[k] !== null) out[k] = p[k]
  if (p.alpha) out.alpha = 1
  if (p.draft) out.draft = 1
  return out
}
