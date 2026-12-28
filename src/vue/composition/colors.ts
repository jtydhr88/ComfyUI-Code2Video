export interface CanvasTheme { bg: string; panel: string; fg: string; dim: string; border: string; accent: string; playhead: string; stage: string; light: boolean }

function pick (s: CSSStyleDeclaration, names: string[], fallback: string): string {
  for (const n of names) {
    const v = s.getPropertyValue(n).trim()
    if (v) return v
  }
  return fallback
}

export function canvasTheme (el: Element): CanvasTheme {
  const s = getComputedStyle(el)
  const bg = pick(s, ['--node-component-surface', '--comfy-menu-bg'], '#202124')
  return {
    bg,
    panel: pick(s, ['--input', '--comfy-input-bg'], '#2a2b2f'),
    fg: pick(s, ['--foreground', '--input-text'], '#e0e0e0'),
    dim: pick(s, ['--muted-foreground', '--descrip-text'], '#9a9ca3'),
    border: pick(s, ['--node-border', '--border-color'], '#3d3f45'),
    accent: pick(s, ['--primary', '--p-primary-color'], '#3b8cff'),
    playhead: pick(s, ['--destructive', '--error-text'], '#ff4d4f'),
    stage: pick(s, ['--background'], '#111214'),
    light: luminance(bg) > 0.5,
  }
}

let scratch: CanvasRenderingContext2D | null | undefined

export function luminance (css: string): number {
  if (scratch === undefined) scratch = document.createElement('canvas').getContext('2d')
  if (!scratch) return 0
  scratch.fillStyle = '#000'
  scratch.fillStyle = css
  const v = String(scratch.fillStyle)
  const m = v.match(/^#([0-9a-f]{6})/i)
  const [r, g, b] = m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : (v.match(/[\d.]+/g)?.map(Number) ?? [0, 0, 0])
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
}

const KIND_HUES: Record<string, number> = {
  text: 212, captions: 200, counter: 190, chart: 170, shape: 145, background: 120, image: 280, video: 265,
  lottie: 300, shader: 320, code: 330, scene3d: 10, particles: 40, group: 30, sequence: 24, precomp: 48,
  adjustment: 350, spectrum: 180, callout: 225, cursor: 235, device: 250, route: 160, audio: 175,
}

export function kindColor (kind: string, light = false, alpha = 1): string {
  if (kind === 'background' || kind === 'adjustment') return `hsla(220, 8%, ${light ? 55 : 46}%, ${alpha})`
  const h = KIND_HUES[kind] ?? ((kind.split('').reduce((a, c) => a + c.charCodeAt(0), 0) * 37) % 360)
  return `hsla(${h}, ${light ? 55 : 50}%, 52%, ${alpha})`
}

export function fitCanvas (canvas: HTMLCanvasElement, ctx: CanvasRenderingContext2D): { w: number; h: number } {
  const dpr = window.devicePixelRatio || 1
  const w = canvas.clientWidth, h = canvas.clientHeight
  const bw = Math.max(1, Math.round(w * dpr)), bh = Math.max(1, Math.round(h * dpr))
  if (canvas.width !== bw || canvas.height !== bh) { canvas.width = bw; canvas.height = bh }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  return { w, h }
}
