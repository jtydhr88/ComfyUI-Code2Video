import { useDebounceFn } from '@vueuse/core'
import { type Ref, shallowRef, watch } from 'vue'

import type { PreviewClient } from '../../core/previewClient'
import type { PreviewInfo } from '../../core/types'
import { type Envelope, envelope } from '../../core/waveform'

export interface Thumbs { img: HTMLImageElement; times: number[]; w: number; h: number }

async function decode (sound: Promise<ArrayBuffer>): Promise<Envelope> {
  const audio = await new OfflineAudioContext(1, 1, 48000).decodeAudioData(await sound)
  return envelope(Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i)), audio.sampleRate)
}

function trackKey (info: PreviewInfo, k: number): string {
  const t = ((info.composition?.audio as { params?: Record<string, unknown> }[] | undefined) ?? [])[k]
  const { start: _start, ...rest } = t?.params ?? {}
  return JSON.stringify([rest, info.duration])
}

export function useMedia (client: PreviewClient, info: Ref<PreviewInfo | null>) {
  const mix = shallowRef<Envelope | null>(null)
  const tracks = shallowRef<(Envelope | null)[]>([])
  const thumbs = shallowRef<Thumbs | null>(null)
  const cache = new Map<string, Promise<Envelope | null>>()
  let mixId: string | null = null

  function trackEnvelope (id: string, k: number, key: string) {
    let p = cache.get(key)
    if (!p) {
      p = decode(client.audio(id, k)).catch(() => null)
      cache.set(key, p)
    }
    return p
  }

  const loadThumbs = useDebounceFn((i: PreviewInfo) => {
    const n = Math.max(4, Math.min(24, Math.round(i.duration / 0.5)))
    const times = Array.from({ length: n }, (_, k) => (k * i.duration) / n)
    const img = new Image()
    img.onload = () => { if (info.value?.id === i.id) thumbs.value = { img, times, w: img.naturalWidth / n, h: img.naturalHeight } }
    img.src = client.filmstripUrl(i.id!, { n, h: 72, from: 0, to: (i.duration * (n - 1)) / n })
  }, 400)

  watch(info, (i) => {
    if (!i?.id) return
    if (!i.audio) { mixId = null; mix.value = null }
    else if (i.id !== mixId) {
      const id = mixId = i.id
      decode(client.audio(id)).then((e) => { if (mixId === id) mix.value = e }).catch(() => {})
    }
    const n = i.audio_tracks?.length ?? 0
    const keys = Array.from({ length: n }, (_, k) => trackKey(i, k))
    if (tracks.value.length !== n) tracks.value = Array.from({ length: n }, () => null)
    keys.forEach((key, k) => {
      void trackEnvelope(i.id!, k, key).then((e) => {
        if (info.value && trackKey(info.value, k) !== key) return
        const next = tracks.value.slice()
        next[k] = e
        tracks.value = next
      })
    })
    if (!i.native.covered) { thumbs.value = null; return }
    void loadThumbs(i)
  })

  return { mix, tracks, thumbs }
}
