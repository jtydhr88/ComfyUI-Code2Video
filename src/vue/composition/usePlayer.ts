import { useRafFn, useResizeObserver } from '@vueuse/core'
import { computed, onMounted, onUnmounted, type Ref, ref, shallowRef, watch } from 'vue'

import { type FrameHeader, type FrameParams, type PreviewClient, PreviewError, type PreviewStream } from '../../core/previewClient'
import type { PreviewInfo } from '../../core/types'
import { fitCanvas } from './colors'

export interface StageMessage { code: string; message: string; node?: string; told?: boolean; uncovered?: NonNullable<PreviewInfo['native']['uncovered']> }

const BUCKETS = [240, 360, 480, 640, 720, 960, 1280, 1600, 1920, 2560, 3840]

export interface PlayerInputs {
  info: Ref<PreviewInfo | null>
  error: Ref<unknown>
  range: Ref<[number, number] | null>
  solo: Ref<string | null>
  onTime: (t: number) => void
}

export function usePlayer (client: PreviewClient, stage: Ref<HTMLDivElement | null>, canvas: Ref<HTMLCanvasElement | null>, audio: Ref<HTMLAudioElement | null>, inp: PlayerInputs) {
  const frame = ref(0)
  const playing = ref(false)
  const zoom = ref<number | 'fit'>('fit')
  const loop = ref(false)
  const muted = ref(false)
  const loading = ref(false)
  const message = shallowRef<StageMessage | null>(null)
  const pan = { x: 0, y: 0 }
  const buffer = new Map<number, Blob>()
  let bitmap: ImageBitmap | null = null
  let bitmapFrame = -1
  let clock0 = 0
  let playTo = 0
  let lastSize = ''
  let destroyed = false
  let stream: PreviewStream | null = null

  const info = inp.info
  const time = computed(() => (info.value ? frame.value / info.value.fps : 0))
  const hasAudio = computed(() => !!info.value?.audio)

  function setMessage (m: StageMessage | null) { message.value = m }

  function notCovered (i: PreviewInfo, layers?: StageMessage['uncovered']) {
    setMessage({ code: 'not_covered', message: i.native.message, uncovered: layers ?? i.native.uncovered ?? [] })
  }

  function maxSide (): number {
    const i = info.value!
    const dpr = window.devicePixelRatio || 1
    const sw = stage.value?.clientWidth || 320, sh = stage.value?.clientHeight || 180
    const fitW = Math.min(sw, sh * (i.width / i.height))
    const scale = zoom.value === 'fit' ? fitW / i.width : zoom.value
    const want = Math.max(i.width, i.height) * scale * dpr
    return Math.min(BUCKETS.find((x) => x >= want) ?? 3840, Math.max(i.width, i.height), 3840)
  }

  function params (transient: boolean): FrameParams {
    const p: FrameParams = { fmt: 'jpeg', q: transient ? 70 : 85 }
    if (zoom.value === 1 && (window.devicePixelRatio || 1) <= 1.01) p.scale = 1
    else p.max_side = maxSide()
    if (inp.solo.value !== null) p.solo = inp.solo.value
    if (transient) p.draft = true
    return p
  }

  function requestFrame (transient: boolean) {
    const i = info.value
    if (!i?.id || destroyed || !stream) return
    if (!i.native.covered) { if (!message.value || message.value.code === 'not_covered') notCovered(i); return }
    loading.value = true
    stream.seek(i.id, frame.value, params(transient)).catch((e: Error) => {
      loading.value = false
      setMessage({ code: 'connection', message: String(e.message ?? e) })
    })
  }

  function drawRect () {
    const i = info.value
    const s = stage.value
    if (!i || !s) return null
    const sw = s.clientWidth, sh = s.clientHeight, aspect = i.width / i.height
    const w = zoom.value === 'fit' ? Math.min(sw, sh * aspect) : (i.width * zoom.value) / (window.devicePixelRatio || 1)
    const h = w / aspect
    return { x: (sw - w) / 2 + pan.x, y: (sh - h) / 2 + pan.y, w, h }
  }

  function fractionAt (x: number, y: number): [number, number] | null {
    const r = drawRect()
    return r && [+((x - r.x) / r.w).toFixed(4), +((y - r.y) / r.h).toFixed(4)]
  }

  function placeOf ([x, y]: [number, number]): [number, number] {
    const r = drawRect()
    return r ? [r.x + x * r.w, r.y + y * r.h] : [0, 0]
  }

  function draw () {
    const c = canvas.value?.getContext('2d')
    if (!c || !canvas.value) return
    const { w, h } = fitCanvas(canvas.value, c)
    c.clearRect(0, 0, w, h)
    const r = drawRect()
    if (!r || !bitmap) return
    c.imageSmoothingEnabled = !(zoom.value !== 'fit' && zoom.value >= 2)
    c.imageSmoothingQuality = 'high'
    c.drawImage(bitmap, Math.round(r.x), Math.round(r.y), Math.round(r.w), Math.round(r.h))
  }

  async function show (blob: Blob, f: number) {
    let bmp: ImageBitmap
    try { bmp = await createImageBitmap(blob) } catch { return }
    if (destroyed) { bmp.close(); return }
    bitmap?.close()
    bitmap = bmp
    bitmapFrame = f
    draw()
  }

  function onFrame (h: FrameHeader, blob: Blob) {
    if (!info.value || h.id !== info.value.id) return
    if (h.mode === 'play') { buffer.set(h.f, blob); return }
    loading.value = false
    if (playing.value) return
    if (message.value?.code === 'connection') setMessage(null)
    void show(blob, h.f)
  }

  function onStreamError (e: { error: string; message: string; [k: string]: unknown }) {
    loading.value = false
    if (e.error === 'superseded') return
    if (e.error === 'not_covered' && info.value) { notCovered(info.value, e.layers as StageMessage['uncovered']); return }
    setMessage({ code: e.error, message: e.message })
  }

  const raf = useRafFn(tick, { immediate: false })

  function tick () {
    const i = info.value
    const a = audio.value
    if (!playing.value || !i?.id) return
    const now = i.audio && a && !a.paused ? a.currentTime : (performance.now() - clock0) / 1000
    const endF = Math.round(playTo * i.fps) - 1
    const target = Math.min(Math.floor(now * i.fps + 1e-6), endF)
    let best = -1
    for (const f of buffer.keys()) if (f <= target && f > best) best = f
    if (best >= 0 && best !== bitmapFrame) {
      const blob = buffer.get(best)!
      for (const f of [...buffer.keys()]) if (f <= best) buffer.delete(f)
      frame.value = best
      void show(blob, best)
      inp.onTime(best / i.fps)
    }
    if (target >= endF && (best >= endF || now > playTo + 0.5)) {
      if (loop.value) startPlay(inp.range.value ? inp.range.value[0] : 0)
      else pause()
    }
  }

  function startPlay (t: number) {
    const i = info.value
    if (!i?.id || !stream) return
    stream.stop()
    playing.value = true
    buffer.clear()
    playTo = inp.range.value ? inp.range.value[1] : i.duration
    void stream.play(i.id, t, playTo, params(false), { ahead: 0.6, window: 4 })
    const a = audio.value
    if (i.audio && a) {
      a.currentTime = t
      void a.play().catch(() => {})
    }
    clock0 = performance.now() - t * 1000
    raf.resume()
  }

  function play () {
    const i = info.value
    if (!i?.id || playing.value || !i.native.covered) return
    const [a, b] = inp.range.value ?? [0, i.duration]
    let t = time.value
    if (t >= b - 1 / i.fps || t < a) t = a
    startPlay(t)
  }

  function pause () {
    if (!playing.value) return
    playing.value = false
    raf.pause()
    stream?.stop()
    audio.value?.pause()
    buffer.clear()
    requestFrame(false)
  }

  function toggle () {
    if (playing.value) pause()
    else play()
  }

  function seek (t: number, transient = false) {
    const i = info.value
    if (!i) return
    const f = Math.max(0, Math.min(i.frames - 1, Math.round(t * i.fps)))
    if (playing.value) pause()
    frame.value = f
    inp.onTime(f / i.fps)
    requestFrame(transient)
  }

  function step (n: number) {
    if (info.value) seek((frame.value + n) / info.value.fps)
  }

  function setZoom (z: number | 'fit') {
    zoom.value = z
    if (z === 'fit') { pan.x = 0; pan.y = 0 }
    draw()
    if (!playing.value) requestFrame(false)
  }

  function zoomBy (f: number) {
    const i = info.value
    const r = drawRect()
    if (!i || !r) return
    const cur = zoom.value === 'fit' ? (r.w * (window.devicePixelRatio || 1)) / i.width : zoom.value
    const z = Math.min(8, Math.max(0.05, cur * f))
    setZoom(Math.abs(z - 1) < 0.04 ? 1 : +z.toFixed(3))
  }

  function panBy (dx: number, dy: number) {
    pan.x += dx
    pan.y += dy
    draw()
  }

  async function chromeFrame () {
    const i = info.value
    if (!i?.id) return
    loading.value = true
    try {
      const blob = await client.frame(i.id, { f: frame.value, max_side: maxSide(), fallback: 'chrome', solo: inp.solo.value })
      setMessage(null)
      await show(blob, frame.value)
    } catch (err) {
      setMessage({ code: err instanceof PreviewError ? err.code : 'error', message: (err as Error).message })
    } finally {
      loading.value = false
    }
  }

  let opened = false
  watch(info, (i, prev) => {
    setMessage(null)
    if (!i || !i.id) {
      pause()
      const told = i?.told?.filter((x) => x.level === 'error')
      if (i) setMessage(told?.length ? { code: 'invalid', message: told.map((x) => x.text).join('\n'), node: told[0].node ?? undefined, told: true }
        : { code: 'invalid', message: (i.issues || []).map((x) => `${x.path}: ${x.message}`).join('\n') })
      return
    }
    if (!opened && i.poster) {
      frame.value = Math.round(i.poster.t * i.fps)
      inp.onTime(i.poster.t)
    }
    opened = true
    frame.value = Math.min(frame.value, i.frames - 1)
    if (!prev || prev.id !== i.id) buffer.clear()
    if (playing.value) startPlay(time.value)
    else requestFrame(false)
  })

  watch(inp.error, (err) => {
    if (!err) return
    pause()
    setMessage(err instanceof PreviewError ? { code: err.code, message: err.message, node: typeof err.data.node === 'string' ? err.data.node : undefined, told: 'node' in err.data } : { code: 'error', message: String((err as Error).message ?? err) })
  })

  watch(inp.solo, () => {
    buffer.clear()
    if (playing.value) startPlay(time.value)
    else requestFrame(false)
  })

  watch(muted, (m) => { if (audio.value) audio.value.muted = m })

  useResizeObserver(stage, () => {
    draw()
    const s = stage.value
    if (!s || !info.value?.id) return
    const key = `${s.clientWidth}x${s.clientHeight}`
    if (key === lastSize) return
    const before = lastSize && bitmap ? Math.max(bitmap.width, bitmap.height) : 0
    lastSize = key
    if (!playing.value && maxSide() !== before) requestFrame(false)
  })

  onMounted(() => {
    stream = client.stream()
    stream.onFrame = onFrame
    stream.onError = onStreamError
    if (info.value) requestFrame(false)
  })

  onUnmounted(() => {
    destroyed = true
    raf.pause()
    stream?.close()
    audio.value?.pause()
    bitmap?.close()
  })

  return { frame, time, playing, zoom, loop, muted, loading, message, hasAudio, seek, step, toggle, play, pause, setZoom, zoomBy, panBy, chromeFrame, fractionAt, placeOf }
}
