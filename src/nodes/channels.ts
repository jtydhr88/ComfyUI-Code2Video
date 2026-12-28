import type { Field } from '../core/fields'

const pair = (name: string, shown: number, hidden: number, more: Partial<Field> = {}): Field => ({ name, type: 'vec2', labels: ['hidden', 'shown'], default: [hidden, shown], optional: true, ...more })

export const CHANNELS: Field[] = [
  pair('opacity', 1, 0), pair('scale', 1, 0), pair('dx', 0, 1, { step: 0.1 }), pair('dy', 0, 1, { step: 0.1 }),
  pair('rotation', 0, 90, { step: 1 }), pair('rotation_x', 0, 90, { step: 1 }), pair('rotation_y', 0, 90, { step: 1 }),
  pair('blur', 0, 0.3), pair('z', 0, -2, { step: 0.1 }), pair('fill_opacity', 1, 0),
]

export const TILE_PROPERTIES = ['dx', 'dy', 'rotation', 'rotation_x', 'rotation_y', 'scale', 'opacity']
