interface ScreenPoint { clientX: number; clientY: number }

export function zoomOf (el: Element): number {
  const w = (el as HTMLElement).offsetWidth
  return w ? el.getBoundingClientRect().width / w || 1 : 1
}

export function localPoint (el: Element, e: ScreenPoint): [number, number] {
  const m = el instanceof SVGGraphicsElement ? el.getScreenCTM() : null
  if (m) {
    const q = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse())
    return [q.x, q.y]
  }
  const r = el.getBoundingClientRect()
  const z = zoomOf(el)
  return [(e.clientX - r.left) / z, (e.clientY - r.top) / z]
}

export function fractionPoint (el: Element, e: ScreenPoint): [number, number] {
  const r = el.getBoundingClientRect()
  return [(e.clientX - r.left) / (r.width || 1), (e.clientY - r.top) / (r.height || 1)]
}
