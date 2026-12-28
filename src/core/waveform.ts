export function waveformPeaks(samples: Float32Array, columns: number): Float32Array {
  const cols = Math.max(0, Math.floor(columns))
  const out = new Float32Array(cols * 2)
  if (samples.length === 0 || cols === 0) return out
  for (let x = 0; x < cols; x++) {
    const a = Math.floor((x * samples.length) / cols)
    const b = Math.max(a + 1, Math.floor(((x + 1) * samples.length) / cols))
    let mn = Infinity
    let mx = -Infinity
    for (let i = a; i < Math.min(b, samples.length); i++) {
      const s = samples[i]
      if (s < mn) mn = s
      if (s > mx) mx = s
    }
    if (mn > mx) {
      mn = 0
      mx = 0
    }
    out[x * 2] = Math.max(-1, mn)
    out[x * 2 + 1] = Math.min(1, mx)
  }
  return out
}

export function mixToMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 1) return channels[0].slice()
  const mono = new Float32Array(channels[0]?.length ?? 0)
  for (const data of channels) for (let i = 0; i < data.length; i++) mono[i] += data[i] / channels.length
  return mono
}

export interface Envelope { peaks: Float32Array; rate: number }

export function envelope (channels: Float32Array[], sampleRate: number, rate = 200): Envelope {
  const mono = mixToMono(channels)
  const block = Math.max(1, Math.round(sampleRate / rate))
  const n = Math.ceil(mono.length / block)
  const peaks = new Float32Array(n * 2)
  for (let i = 0; i < n; i++) {
    let mn = 0, mx = 0
    for (let j = i * block, e = Math.min(mono.length, j + block); j < e; j++) { const s = mono[j]; if (s < mn) mn = s; if (s > mx) mx = s }
    peaks[i * 2] = mn
    peaks[i * 2 + 1] = mx
  }
  return { peaks, rate: sampleRate / block }
}

export function envelopeSpan (env: Envelope): number {
  return env.peaks.length / 2 / env.rate
}

export function envelopeAt (env: Envelope, t0: number, t1: number): [number, number] {
  const n = env.peaks.length / 2
  const a = Math.floor(t0 * env.rate), b = Math.max(a + 1, Math.floor(t1 * env.rate))
  let mn = 0, mx = 0
  for (let i = Math.max(0, a); i < Math.min(n, b); i++) {
    if (env.peaks[i * 2] < mn) mn = env.peaks[i * 2]
    if (env.peaks[i * 2 + 1] > mx) mx = env.peaks[i * 2 + 1]
  }
  return [mn, mx]
}
