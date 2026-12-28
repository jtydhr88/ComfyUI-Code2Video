import type { Field, FieldType } from './fields'
import { isColor } from './values'

const UNIFORM = /^[ \t]*uniform\s+(?:(?:low|medium|high)p\s+)?(float|int|bool|vec[234])\s+u_(\w+)\s*;[ \t]*(?:\/\/[ \t]*default[ \t]*:?[ \t]*(.+))?$/gm
const GIVEN = new Set(['resolution', 'time', 'frame', 'fps', 'duration'])
const TYPES: Record<string, FieldType> = { float: 'number', int: 'int', bool: 'bool', vec2: 'vec2', vec3: 'vec3', vec4: 'vec4' }

function value (text: string | undefined): unknown {
  if (!text) return undefined
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

export function uniformFields (code: string): Field[] {
  return [...code.matchAll(UNIFORM)].filter(([, , name]) => !GIVEN.has(name)).map(([, type, name, text]) => {
    const given = value(text)
    return { name, type: isColor(given) ? 'color' : TYPES[type], default: given }
  })
}
