export type GlslKind = '' | 'keyword' | 'type' | 'builtin' | 'number' | 'comment' | 'preprocessor' | 'uniform'
export interface GlslToken { text: string; kind: GlslKind }

const KEYWORDS = 'if else for while do return break continue discard switch case default const uniform in out inout varying attribute layout precision highp mediump lowp struct true false #version'
const TYPES = 'void bool int uint float double vec2 vec3 vec4 ivec2 ivec3 ivec4 uvec2 uvec3 uvec4 bvec2 bvec3 bvec4 mat2 mat3 mat4 mat2x2 mat3x3 mat4x4 sampler2D samplerCube sampler3D'
const BUILTINS = 'radians degrees sin cos tan asin acos atan pow exp log exp2 log2 sqrt inversesqrt abs sign floor ceil fract mod min max clamp mix step smoothstep length distance dot cross normalize reflect refract texture texture2D textureLod texelFetch textureSize dFdx dFdy fwidth round trunc gl_FragCoord gl_FragColor main'
const WORDS = new Map<string, GlslKind>([
  ...KEYWORDS.split(' ').map((w) => [w, 'keyword'] as const),
  ...TYPES.split(' ').map((w) => [w, 'type'] as const),
  ...BUILTINS.split(' ').map((w) => [w, 'builtin'] as const),
])

const TOKEN = /(\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|(^[ \t]*#[^\n]*)|(\b\d+\.?\d*(?:[eE][-+]?\d+)?[uf]?\b|\.\d+(?:[eE][-+]?\d+)?\b)|([A-Za-z_]\w*)/gm

export function glslUniforms (src: string): Set<string> {
  return new Set([...src.matchAll(/\buniform\s+\w+\s+(\w+)/g)].map((m) => m[1]))
}

export function tokenizeGlsl (src: string): GlslToken[] {
  const uniforms = glslUniforms(src)
  const out: GlslToken[] = []
  let last = 0
  const push = (text: string, kind: GlslKind) => {
    if (!text) return
    const prev = out[out.length - 1]
    if (prev && prev.kind === kind) prev.text += text
    else out.push({ text, kind })
  }
  for (const m of src.matchAll(TOKEN)) {
    push(src.slice(last, m.index), '')
    const [tok, com, pre, num, word] = m
    const kind: GlslKind = com ? 'comment' : pre ? 'preprocessor' : num ? 'number'
      : word ? (WORDS.get(word) ?? (uniforms.has(word) || /^u[A-Z_]/.test(word) ? 'uniform' : '')) : ''
    push(tok, kind)
    last = (m.index ?? 0) + tok.length
  }
  push(src.slice(last), '')
  return out
}

export function indentSelection (text: string, start: number, end: number): { text: string; caret: number } {
  return { text: text.slice(0, start) + '  ' + text.slice(end), caret: start + 2 }
}
