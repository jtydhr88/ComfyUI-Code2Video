import type { Field } from '../core/fields'
import type { Codec } from '../core/rows'
import { ANY } from '../core/scrub'

type Spec = Record<string, unknown> & { widgetType: string }

const COLOR: Spec = { widgetType: 'C2V_FILL', solid: true }
const FONT: Spec = { widgetType: 'C2V_FILE', files: 'font', accept: '.ttf,.otf,.woff,.woff2', folder: 'fonts', plain: true }
const vector = (labels: string, more: Record<string, unknown> = {}): Spec => ({ widgetType: 'C2V_VECTOR', labels: labels.split(' '), ...more })
const typed = (f: Field): Field => ({ ...f, accepts: ANY, ...(f.of && { of: typed(f.of) }) })
const rows = (codec: Codec, fields: Field[], more: Record<string, unknown> = {}): Spec => ({ widgetType: 'C2V_ROWS', codec, fields: fields.map(typed), ...more })
const form = (source: string): Spec => ({ widgetType: 'C2V_FORM', source })
const pick = (source: string, more: Record<string, unknown> = {}): Spec => ({ widgetType: 'C2V_PICK', source, ...more })

const seconds: Field = { name: 'value', type: 'number', unit: 's', min: 0, step: 0.1 }
const fraction: Field = { name: 'value', type: 'number', step: 0.01 }
const times = (json: boolean, keyword?: string) => rows({ kind: 'numbers', json, keyword }, [seconds])
const colors = (json: boolean) => rows({ kind: 'words', json }, [{ name: 'value', type: 'color' }])
const list = (type: Field['type'], optional: string): Field[] => optional.split(' ').map((name) => ({ name, type, optional: true }))
const t: Field = { name: 't', type: 'number', unit: 's', min: 0, step: 0.1 }
const at: Field = { ...t, name: 'at' }
const length: Field = { name: 'duration', type: 'number', unit: 's', min: 0, step: 0.1, default: 0.5 }
const easing: Field = { name: 'easing', type: 'pick', source: 'easings', optional: true, default: 'easeInOutCubic' }
const spin = { step: 1, unit: 'deg' }

const DASH = rows({ kind: 'numbers', json: true }, [{ ...fraction, min: 0, step: 0.001, default: 0.01, unit: 'h' }])
const TAPER = rows({ kind: 'pairs', keys: ['position', 'width'] }, [{ name: 'position', type: 'number', min: 0, max: 1 }, { name: 'width', type: 'number', min: 0, default: 1 }])
const BOUNDS = vector('west south east north', { step: 1, unit: 'deg' })
const VALUES = form('values')
const DRIVEN = pick('driven', { each: 'values' })
const TOON = { shade_color: COLOR, rim_color: COLOR, outline_color: COLOR }
const MODEL = {
  ...TOON,
  tint: COLOR,
  parts_json: rows({ kind: 'objects' }, [
    { name: 'name', type: 'pick', source: 'parts' }, ...list('bool', 'visible'), ...list('color', 'color tint emissive'),
    { name: 'opacity', type: 'number', min: 0, max: 1, default: 1, optional: true },
    ...['metalness', 'roughness'].map((name): Field => ({ name, type: 'number', min: 0, default: 0.5, optional: true })),
    ...list('vec3', 'position'), { name: 'rotation', type: 'vec3', ...spin, optional: true }, { name: 'scale', type: 'number', min: 0, default: 1, optional: true },
    { name: 'explode', type: 'number', optional: true }, ...list('vec3', 'pivot'),
  ]),
  markers_json: rows({ kind: 'named' }, [
    { name: 'name', type: 'string' }, { name: 'point', type: 'vec3' }, { name: 'facing', type: 'vec3', default: [0, 0, 1], optional: true },
    { name: 'up', type: 'vec3', default: [0, 1, 0], optional: true }, { name: 'size', type: 'number', min: 0, default: 0.25, optional: true }, { name: 'part', type: 'pick', source: 'parts', optional: true },
  ]),
}
const vary = (source: string) => rows({ kind: 'objects' }, [
  { name: 'property', type: 'pick', source, default: 'rotation' }, { name: 'from', type: 'any', default: 0 }, { name: 'to', type: 'any', default: 1 },
  { name: 'mode', type: 'enum', options: ['linear', 'pingpong', 'random'] }, { name: 'seed', type: 'int', optional: true, default: 1 },
])
const TILE_EASING: Spec = { widgetType: 'C2V_EASING' }

export const WIDGETS: Record<string, Record<string, Spec>> = {
  C2V_3DCamera: {
    times: times(false),
    keys_json: rows({ kind: 'objects' }, [
      t, { name: 'position', type: 'vec3', default: [0, 0, 5] }, { name: 'target', type: 'vec3' }, { name: 'fov', type: 'number', min: 0.1, max: 360, default: 50, step: 1, unit: 'deg', optional: true },
      { name: 'quaternion', type: 'vec4', default: [0, 0, 0, 1], optional: true }, { name: 'roll', type: 'number', ...spin, optional: true }, easing,
    ]),
  },
  C2V_3DEmitter: { extent: vector('x y z', { min: 0, step: 0.1 }), velocity: vector('x y z', { step: 0.1 }), gravity: vector('x y z', { step: 0.1 }) },
  C2V_3DInstances: {
    grid: vector('columns rows layers', { step: 1, min: 1 }),
    spacing: vector('x y z', { step: 0.1 }),
    size: vector('x y z', { step: 0.1, min: 0 }),
    turn: vector('x y z', { ...spin }),
    tiles: vector('columns rows', { step: 1, min: 1, optional: true, start: [1, 1] }),
    colors: colors(false),
    list_json: rows({ kind: 'objects' }, [{ name: 'position', type: 'vec3' }, { name: 'rotation', type: 'vec3', ...spin, optional: true }, { name: 'scale', type: 'number', min: 0, default: 1, optional: true }, ...list('color', 'color'), { name: 'region', type: 'vec4', default: [0, 0, 1, 1], optional: true }]),
  },
  C2V_3DLights: {
    color: COLOR, ground_color: COLOR, sky_color: COLOR, fill_ground_color: COLOR,
    lights_json: rows({ kind: 'objects' }, [
      { name: 'type', type: 'enum', options: ['ambient', 'hemisphere', 'directional', 'point', 'spot', 'rectArea'], default: 'point' }, { name: 'color', type: 'color' }, { name: 'intensity', type: 'number', min: 0, default: 3, step: 0.1 },
      { name: 'position', type: 'xyz', optional: true, default: { x: 2, y: 4, z: 3 } }, { name: 'target', type: 'xyz', optional: true }, { name: 'range', type: 'number', min: 0, optional: true },
      { name: 'inner_cone_angle', type: 'number', min: 0, max: 90, step: 1, unit: 'deg', default: 20, optional: true }, { name: 'outer_cone_angle', type: 'number', min: 1, max: 90, step: 1, unit: 'deg', default: 30, optional: true },
      { name: 'ground_color', type: 'color', default: '#444444', optional: true }, { name: 'width', type: 'number', min: 0, default: 2, optional: true }, { name: 'height', type: 'number', min: 0, default: 1, optional: true },
      { name: 'cast_shadow', type: 'bool', default: true, optional: true }, { name: 'radius', type: 'number', min: 0, optional: true }, { name: 'volume', type: 'number', min: 0, step: 0.001, optional: true },
    ]),
  },
  C2V_3DModel: { ...MODEL, animation: pick('clips'), animation2: pick('clips') },
  C2V_3DScriptModel: MODEL,
  C2V_3DPasses: { times: times(false), layer: pick('scenes') },
  C2V_3DPrimitive: {
    ...TOON, color: COLOR, emissive: COLOR, font: FONT,
    texture_region: vector('left top right bottom', { optional: true, start: [0, 0, 1, 1] }),
    texture_tiling: vector('repeat_u repeat_v offset_u offset_v', { step: 0.1, optional: true, start: [1, 1], atLeast: 2 }),
  },
  C2V_Anchor: { layer_id: pick('layerIds'), anchor: pick('anchors') },
  C2V_Animate: { property: pick('properties') },
  C2V_BatchToLayers: { times: rows({ kind: 'pairs', keys: ['start', 'duration'] }, [{ ...t, name: 'start' }, { ...length, default: 2 }]), transition_params: form('transition') },
  C2V_BeatTime: { beats: times(true) },
  C2V_CalloutLayer: { target: vector('x y', { pick: true }), elbow: vector('x y', { pick: true }), region: vector('width height', { min: 0 }) },
  C2V_CaptionsLayer: { marker_colors: colors(true) },
  C2V_ChartLayer: {
    data: { widgetType: 'C2V_TABLE' },
    colors: colors(true),
    steps: rows({ kind: 'objects' }, [at, { name: 'data', type: 'text', default: 'label,value\nA,3\nB,5\nC,2' }, { ...length, default: 1.5, optional: true }, easing]),
  },
  C2V_CheckComposition: { param_values: VALUES },
  C2V_CodeLayer: { params: form('free') },
  C2V_Composition: { background: COLOR },
  C2V_CursorLayer: {
    path: rows({ kind: 'lines', keys: ['t', 'x', 'y'], colon: true }, [t, { ...fraction, name: 'x' }, { ...fraction, name: 'y' }, easing], { pick: ['x', 'y'] }),
    clicks: rows({ kind: 'numbers' }, [seconds, { ...t, optional: true }, ...list('number', 'x y')]),
  },
  C2V_CustomEffect: {
    params: rows({ kind: 'named' }, [
      { name: 'name', type: 'string', default: 'amount' }, { name: 'type', type: 'enum', options: ['number', 'int', 'bool', 'enum', 'color', 'vec2', 'vec3', 'image'], default: 'number' }, { name: 'default', type: 'any', default: 0 },
      { name: 'min', type: 'number', optional: true }, { name: 'max', type: 'number', optional: true, default: 1 }, { name: 'options', type: 'json', optional: true, default: ['a', 'b'] },
      { name: 'unit', type: 'enum', options: ['h', 'deg', 'rad'], optional: true }, { name: 'doc', type: 'string', optional: true },
    ]),
    pad: rows({ kind: 'dict' }, [{ name: 'name', type: 'pick', source: 'declared' }, { name: 'value', type: 'number', default: 1, step: 0.1 }]),
  },
  C2V_DepthSplit: { edges: rows({ kind: 'numbers' }, [{ ...fraction, min: 0, max: 1, default: 0.5 }]) },
  C2V_Echo: { value_params: DRIVEN },
  C2V_Effect: { params: form('effect'), value_params: DRIVEN, image_param: pick('imageParams') },
  C2V_FormValue: { name: pick('formParams') },
  C2V_Group: { area: vector('left top width height') },
  C2V_Keyframes: { times: times(true) },
  C2V_Mask: { value_params: DRIVEN },
  C2V_MathLayer: { part: pick('terms', { many: true }), dash: DASH, taper_profile: TAPER },
  C2V_MotionPath: { points: rows({ kind: 'pairs', keys: ['x', 'y'] }, [{ ...fraction, name: 'x', default: 0.5 }, { ...fraction, name: 'y', default: 0.5 }], { pick: ['x', 'y'] }) },
  C2V_ParticlesLayer: {
    bursts: rows({ kind: 'lines', keys: ['t', 'count'], colon: true }, [t, { name: 'count', type: 'int', min: 0, default: 80 }]),
    colors: colors(false),
    emitter_layer: pick('layerIds'),
    gravity: vector('x y'),
  },
  C2V_Precomp: { values: VALUES },
  C2V_RegionsLayer: {
    bounds: BOUNDS, id_key: pick('regionKeys'), countries: pick('regions', { many: true }),
    steps: rows({ kind: 'objects' }, [
      at, length, { name: 'fill', type: 'map', source: 'regions', of: { name: 'fill', type: 'color', default: '#c0392b' }, optional: true },
      { name: 'opacity', type: 'map', source: 'regions', of: { name: 'opacity', type: 'number', min: 0, max: 1, default: 0.3 }, optional: true }, easing,
    ]),
  },
  C2V_RenderComposition: { param_values: VALUES },
  C2V_RenderFrames: { times: times(false, 'auto'), param_values: VALUES },
  C2V_RenderLayer: { param_values: VALUES },
  C2V_Repeater: { value_params: DRIVEN, vary: vary('layerProperties') },
  C2V_RouteLayer: {
    points: rows({ kind: 'lines', keys: ['lon', 'lat'] }, [{ name: 'lon', type: 'number', step: 0.1 }, { name: 'lat', type: 'number', step: 0.1 }]),
    bounds: BOUNDS,
    stops: rows({ kind: 'lines', keys: ['lon', 'lat'], tail: 'label' }, [{ name: 'lon', type: 'number', step: 0.1 }, { name: 'lat', type: 'number', step: 0.1 }, { name: 'label', type: 'string' }]),
  },
  C2V_Sequence: {
    transition_params: form('transition'),
    transitions: rows({ kind: 'objects' }, [{ name: 'preset', type: 'pick', source: 'transitions', default: 'crossfade' }, { ...length, default: 0.6, optional: true }, easing, { name: 'params', type: 'form', source: 'transition', optional: true }]),
  },
  C2V_ShaderLayer: { uniforms: form('uniforms') },
  C2V_ShapeLayer: { font: FONT, dash: DASH, taper_profile: TAPER },
  C2V_SpectrumLayer: { fill: { widgetType: 'C2V_FILL' }, levels_json: rows({ kind: 'numbers', json: true }, [{ ...fraction, min: 0, max: 1, default: 0.5 }]) },
  C2V_Spring: { targets: rows({ kind: 'lines', keys: ['t', 'value'], colon: true }, [t, { name: 'value', type: 'number', step: 0.1 }]) },
  C2V_Stagger: { times: times(true) },
  C2V_TextAnimator: { easing_custom: pick('easings'), properties: form('channels') },
  C2V_TextLayer: {
    variation: rows({ kind: 'dict' }, [{ name: 'name', type: 'pick', options: ['wght', 'wdth', 'slnt', 'ital', 'opsz'], default: 'wght' }, { name: 'value', type: 'number', step: 1, default: 400 }]),
    font_features: rows({ kind: 'words' }, [{ name: 'value', type: 'pick', options: ['tnum', 'lnum', 'onum', 'pnum', 'zero', 'smcp', 'frac', 'case', 'ss01', 'ss02', 'ss03', 'cv11', 'liga 0', 'calt 0', 'kern 0'], default: 'tnum' }]),
  },
  C2V_TileSplit: { easing: TILE_EASING, exit_easing: TILE_EASING, vary: vary('tileProperties'), exit_vary: vary('tileProperties') },
  C2V_WordTimings: { word: pick('words') },
}

export const TALL: Record<string, number> = { 'C2V_CodeLayer.code': 320, 'C2V_3DScriptModel.script': 240 }

type Inputs = Record<string, [unknown, Record<string, unknown>?]>

export function giveWidgets (def: { name: string; input?: Record<string, Inputs | undefined> }): void {
  for (const [name, spec] of Object.entries(WIDGETS[def.name] ?? {})) {
    for (const inputs of Object.values(def.input ?? {})) if (inputs?.[name]) inputs[name][1] = { ...inputs[name][1], ...spec }
  }
}
