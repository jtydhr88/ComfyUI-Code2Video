export interface Inputs {
  is: (name: string, ...values: unknown[]) => boolean
  text: (name: string) => string
  number: (name: string) => number
  linked: (name: string) => boolean
  from: (name: string, type: string) => boolean
}

type Rule = [names: string, when: (i: Inputs) => boolean]

const TOON: Rule = ['shade_color shade_threshold shade_softness rim_color rim_width rim_strength rim_alpha matcap matcap_strength', (i) => i.is('shading', 'toon')]
const SOLID_BLEND: Rule = ['alpha_cutoff', (i) => !i.is('blend', 'auto')]
const DRAWN: Rule[] = [
  ['hatch_angle hatch_gap hatch_width', (i) => !i.is('fill_style', 'solid')],
  ['seed boil', (i) => !i.is('fill_style', 'solid') || !i.is('stroke_style', 'solid')],
]
const MODEL: Rule[] = [TOON, SOLID_BLEND, ['surface_strength', (i) => !i.is('surface', 'none')]]
const DRIVEN: Rule = ['value_params', (i) => i.linked('values')]
const TRACK: Rule = ['start', (i) => !i.from('audio', 'C2V_AUDIO_TRACK')]
const params = (i: Inputs) => !i.is('transition', 'cut')

const lit = (i: Inputs) => i.linked('environment') || !!i.text('environment_src') || !!i.text('env_maps_json') || !i.is('env_preset', 'none')
const flips = (i: Inputs) => i.is('style', 'roll', 'flap')
const spells = (i: Inputs) => flips(i) && !!i.text('text')
const highlighted = (i: Inputs) => i.number('highlight') >= 0
const waves = (i: Inputs) => i.is('mode', 'waveform')
const turned = (i: Inputs) => !i.is('sprite', 'dot', 'glow', 'streak') || i.is('sprite', 'dot', 'glow') && i.number('flip') > 0

export const SHOWN: Record<string, Rule[]> = {
  C2V_3DCamera: [
    ['times move_duration', (i) => i.linked('cameras')],
    ['easing', (i) => i.linked('cameras')],
    ['position_x position_y position_z target_x target_y target_z', (i) => !i.linked('cameras')],
    ['ortho_height', (i) => i.is('projection', 'orthographic')],
    ['image_circle', (i) => i.is('projection', 'fisheye')],
    ['focus aperture max_blur', (i) => i.is('dof', true)],
  ],
  C2V_3DEmitter: [['extent', (i) => !i.is('shape', 'point')]],
  C2V_3DInstances: [
    ['count size', (i) => i.is('layout', 'random', 'ring')],
    ['grid spacing', (i) => i.is('layout', 'grid')],
    ['list_json', (i) => i.is('layout', 'list')],
  ],
  C2V_3DLights: [
    ['color intensity', (i) => !i.is('light', 'none')],
    ['position_x position_y position_z', (i) => i.is('light', 'directional', 'point', 'spot', 'rectArea')],
    ['target_x target_y target_z', (i) => i.is('light', 'directional', 'spot', 'rectArea')],
    ['range', (i) => i.is('light', 'point', 'spot')],
    ['outer_cone_angle inner_cone_angle volume', (i) => i.is('light', 'spot')],
    ['rect_width rect_height', (i) => i.is('light', 'rectArea')],
    ['ground_color', (i) => i.is('light', 'hemisphere')],
    ['cast_shadow radius', (i) => i.is('light', 'directional', 'point', 'spot')],
    ['caustics only', (i) => i.is('light', 'directional', 'point', 'spot', 'rectArea')],
    ['environment_src', (i) => !i.linked('environment') && !i.text('env_maps_json')],
    ['env_preset', (i) => !i.linked('environment') && !i.text('environment_src') && !i.text('env_maps_json')],
    ['env_times environment_color_space', (i) => i.linked('environment')],
    ['env_intensity env_rotation env_background', lit],
  ],
  C2V_3DModel: [
    ...MODEL,
    ['src', (i) => !i.linked('model_3d')],
    ['model_index', (i) => i.linked('model_info')],
    ['animation_speed animation_offset animation_loop animation_time animation2', (i) => !!i.text('animation')],
    ['animation2_offset animation_mix', (i) => !!i.text('animation') && !!i.text('animation2')],
  ],
  C2V_3DScriptModel: MODEL,
  C2V_3DPasses: [
    ['layer', (i) => !i.from('source', 'C2V_LAYER')],
    ['width height', (i) => !i.from('source', 'C2V_COMPOSITION')],
    ['ao_radius', (i) => i.is('ambient_occlusion', true)],
  ],
  C2V_3DPrimitive: [
    ['width', (i) => !i.is('shape', 'text')],
    ['height', (i) => !i.is('shape', 'text', 'torus')],
    ['depth', (i) => i.is('shape', 'box', 'sphere', 'cylinder', 'cone')],
    ['text font weight text_size', (i) => i.is('shape', 'text')],
    ['extrude_depth bevel', (i) => i.is('shape', 'text', 'svg')],
    ['path', (i) => i.is('shape', 'svg')],
    ['tube', (i) => i.is('shape', 'torus')],
    ['radius', (i) => i.is('shape', 'box', 'plane')],
    ['segments', (i) => !i.is('shape', 'box', 'plane') || i.number('radius') > 0],
    ['color', (i) => !i.is('material', 'shadow')],
    ['metalness roughness transmission ior thickness', (i) => i.is('material', 'standard')],
    ['surface roughness_map metalness_map normal_map normal_scale', (i) => i.is('material', 'standard', 'toon')],
    ['surface_strength', (i) => i.is('material', 'standard', 'toon') && !i.is('surface', 'none')],
    ['clearcoat subsurface sheen anisotropy edge_wear dust marks roughness_variation', (i) => i.is('material', 'standard')],
    ['clearcoat_roughness', (i) => i.is('material', 'standard') && i.number('clearcoat') > 0],
    ['subsurface_radius subsurface_color', (i) => i.is('material', 'standard') && i.number('subsurface') > 0],
    ['sheen_roughness sheen_color', (i) => i.is('material', 'standard') && i.number('sheen') > 0],
    ['anisotropy_rotation', (i) => i.is('material', 'standard') && i.number('anisotropy') > 0],
    ['displacement', (i) => i.is('material', 'standard') && !i.is('surface', 'none')],
    ['emissive emissive_intensity', (i) => !i.is('material', 'shadow')],
    ['texture_src', (i) => !i.linked('texture') && !i.linked('video')],
    ['size_from_texture texture_region', (i) => i.linked('texture') || i.linked('video') || !!i.text('texture_src')],
    ['video_speed video_trim_start video_loop', (i) => i.linked('video')],
    [TOON[0], (i) => i.is('material', 'toon')],
    SOLID_BLEND,
  ],
  C2V_3DScene: [['shadow_map_size ray_traced_shadows', (i) => !i.is('shadows', 'off')]],
  C2V_Anchor: [['layer_id', (i) => !i.linked('layer')]],
  C2V_Animate: [['value_json', (i) => !i.linked('value')]],
  C2V_AudioBands: [TRACK],
  C2V_AudioFeature: [TRACK, ['low_hz high_hz', (i) => i.is('band', 'custom')]],
  C2V_AudioTrack: [['src', (i) => !i.linked('audio')]],
  C2V_BeatGrid: [TRACK],
  C2V_BatchToLayers: [
    ['transition', (i) => i.is('mode', 'sequence')],
    ['transition_duration easing transition_params', (i) => i.is('mode', 'sequence') && params(i)],
    ['interval', (i) => i.is('mode', 'stagger')],
    ['times', (i) => i.is('mode', 'stack', 'stagger')],
  ],
  C2V_CalloutLayer: [
    ['target', (i) => !i.linked('target_anchor')],
    ['elbow elbow_offset', (i) => !i.is('style', 'box', 'spotlight')],
    ['side', (i) => i.is('style', 'line', 'lens', 'ring', 'bracket')],
    ['shoulder', (i) => i.is('style', 'line', 'ring')],
    ['line_color line_width', (i) => !i.is('style', 'spotlight')],
    ['dot_size', (i) => i.is('style', 'bubble', 'ring') || i.is('style', 'line') && i.is('arrow', false)],
    ['arrow', (i) => i.is('style', 'line')],
    ['ring', (i) => i.is('style', 'bubble', 'lens') || i.is('style', 'line') && i.is('arrow', false)],
    ['dash', (i) => i.is('style', 'line', 'lens', 'ring', 'bracket')],
    ['region', (i) => i.is('style', 'box', 'spotlight', 'bracket')],
    ['radius padding', (i) => i.is('style', 'bubble', 'box', 'spotlight')],
    ['fill', (i) => i.is('style', 'bubble', 'box', 'lens')],
    ['zoom source', (i) => i.is('style', 'lens')],
    ['lens_size', (i) => i.is('style', 'lens', 'ring')],
    ['dim dim_color', (i) => i.is('style', 'spotlight')],
    ['shape', (i) => i.is('style', 'box', 'spotlight')],
  ],
  C2V_Camera: [
    ['amount preset_easing', (i) => !i.is('preset', 'none')],
    ...['x', 'y', 'zoom', 'lens', 'shake', 'shake_rotation'].map((n): Rule => [n, (i) => !i.linked(`${n}_anim`)]),
  ],
  C2V_CaptionsLayer: [
    ['highlight_color', (i) => !i.is('highlight', 'none')],
    ['pop_scale pop_from', (i) => i.is('highlight', 'pop')],
    ['marker_colors', (i) => i.is('highlight', 'marker')],
    ['margin', (i) => !i.is('position', 'center')],
  ],
  C2V_ChartLayer: [
    ['axis', (i) => i.is('chart', 'bar', 'hbar', 'line', 'area', 'stacked', 'race')],
    ['axis_color', (i) => i.is('chart', 'bar', 'hbar', 'line', 'area', 'stacked')],
    ['grid_color', (i) => i.is('chart', 'bar', 'hbar', 'line', 'area', 'stacked', 'race')],
    ['legend', (i) => !i.is('chart', 'race', 'segments', 'gauge')],
    ['bar_radius', (i) => i.is('chart', 'bar', 'hbar', 'stacked', 'race', 'segments')],
    ['bar_gap', (i) => i.is('chart', 'bar', 'hbar', 'stacked', 'race')],
    ['line_width dots', (i) => i.is('chart', 'line', 'area', 'radar')],
    ['inner_radius', (i) => i.is('chart', 'donut', 'gauge')],
    ['top_n period period_position', (i) => i.is('chart', 'race')],
    ['cells cell_gap cell_color', (i) => i.is('chart', 'segments')],
    ['start_angle sweep', (i) => i.is('chart', 'gauge')],
    ['track_color', (i) => i.is('chart', 'gauge', 'radar')],
    ['min max', (i) => !i.is('chart', 'pie', 'donut')],
    ['entrance_duration easing', (i) => !i.is('entrance', 'none')],
    ['separator decimal_mark', (i) => !i.text('locale')],
    ['highlight_series highlight_at highlight_color dim_others tooltip', highlighted],
    ['tooltip_fill tooltip_color', (i) => highlighted(i) && !!i.text('tooltip')],
  ],
  C2V_CounterLayer: [
    ['rounding', (i) => i.is('style', 'plain')],
    ['text roll_time', flips],
    ['from_text characters step_time stagger', spells],
    ['from to decimals prefix suffix count_duration easing digits', (i) => !spells(i)],
    ['separator decimal_mark', (i) => !spells(i) && !i.text('locale')],
    ['locale', (i) => !spells(i)],
    ['card_color card_gap card_radius', (i) => i.is('style', 'flap')],
  ],
  C2V_CursorLayer: [
    ['ripple_color ripple_size ripple_width ripple_duration', (i) => i.is('ripple', true)],
    ['trail_color trail_width', (i) => i.number('trail') > 0],
  ],
  C2V_DepthSplit: [['split', (i) => !i.text('edges')]],
  C2V_DeviceMockup: [
    ['title', (i) => i.is('device', 'window', 'browser')],
    ['url url_size url_color', (i) => i.is('device', 'browser')],
    ['screen_fit', (i) => !i.from('screen', 'C2V_LAYER')],
  ],
  C2V_Echo: [DRIVEN],
  C2V_Effect: [
    DRIVEN,
    ['effect', (i) => !i.linked('custom_effect')],
    ['image image_param', (i) => i.linked('custom_effect') || i.is('effect', 'lut')],
    ['image_src', (i) => (i.linked('custom_effect') || i.is('effect', 'lut')) && !i.linked('image')],
  ],
  C2V_Group: [
    ['gap area align', (i) => !i.is('layout', 'none')],
    ['columns rows fill', (i) => i.is('layout', 'grid')],
    ['reflow', (i) => i.is('layout', 'grid', 'split2', 'split2v', 'split3', 'split4')],
    ['justify', (i) => i.is('layout', 'row', 'column')],
  ],
  C2V_ImageLayer: [['src', (i) => !i.linked('image')]],
  C2V_Keyframes: [['curve', (i) => i.is('easing', 'curve')]],
  C2V_LottieLayer: [['json', (i) => !i.text('src')]],
  C2V_Mask: [
    DRIVEN,
    ['shape x y width height rotation', (i) => i.is('mode', 'shape')],
    ['radius', (i) => i.is('mode', 'shape') && i.is('shape', 'roundedRect')],
    ['path', (i) => i.is('mode', 'shape') && i.is('shape', 'path')],
    ['feather', (i) => !i.is('mode', 'layer')],
    ['matte source', (i) => i.is('mode', 'layer')],
    ['mask', (i) => i.is('mode', 'image')],
  ],
  C2V_MathLayer: DRAWN,
  C2V_MotionPath: [['easing', (i) => !i.linked('progress')]],
  C2V_Oscillator: [['seed', (i) => i.is('wave', 'noise', 'wiggle')], ['octaves', (i) => i.is('wave', 'wiggle')]],
  C2V_ParticlesLayer: [
    ['emitter_layer', (i) => i.is('emitter', 'layer')],
    ['emitter_image', (i) => i.is('emitter', 'image')],
    ['emitter_width emitter_angle', (i) => i.is('emitter', 'line', 'box', 'circle', 'ring', 'image')],
    ['emitter_height', (i) => i.is('emitter', 'box', 'circle', 'ring', 'image')],
    ['streak_length', (i) => i.is('sprite', 'streak')],
    ['aspect', (i) => i.is('sprite', 'square', 'image')],
    ['rotation rotation_var spin spin_var', turned],
    ['flip', (i) => !i.is('sprite', 'streak')],
    ['softness softness_var', (i) => i.is('sprite', 'dot', 'glow')],
    ['sprite_image sprite_mask', (i) => i.is('sprite', 'image')],
  ],
  C2V_RegionsLayer: [['countries', (i) => !i.text('src')], ['id_key', (i) => !!i.text('src')]],
  C2V_RenderLayer: [['width height fps', (i) => !i.from('source', 'C2V_COMPOSITION')]],
  C2V_Repeater: [
    DRIVEN,
    ['x y', (i) => i.is('mode', 'linear', 'grid')],
    ['center_x center_y angle orient', (i) => i.is('mode', 'radial')],
    ['columns', (i) => i.is('mode', 'grid')],
  ],
  C2V_RouteLayer: [
    ['map_src', (i) => !i.linked('map')],
    ['marker_size marker_color', (i) => !i.is('marker', 'none')],
    ['orient', (i) => i.is('marker', 'arrow', 'plane')],
  ],
  C2V_Sequence: [['transition_duration easing transition_params', params]],
  C2V_ShaderLayer: [['preset', (i) => !i.text('code')]],
  C2V_ShapeLayer: [
    ['width height', (i) => !i.is('shape', 'text')],
    ['radius', (i) => i.is('shape', 'rect')],
    ['sides', (i) => i.is('shape', 'polygon')],
    ['points inner_radius', (i) => i.is('shape', 'star')],
    ['path', (i) => i.is('shape', 'path')],
    ['text font font_size weight letter_spacing', (i) => i.is('shape', 'text')],
    ['trim_mode', (i) => i.is('shape', 'path', 'text')],
    ...DRAWN,
  ],

  C2V_SpectrumLayer: [
    ['levels', (i) => !waves(i)],
    ['levels_json', (i) => !waves(i) && !i.linked('levels')],
    ['audio dim_color columns', waves],
    ['audio_start', (i) => waves(i) && !i.from('audio', 'C2V_AUDIO_TRACK')],
    ['playhead_color', (i) => waves(i) && !i.is('style', 'circle')],
    ['peak_hold', (i) => !waves(i) && !i.is('style', 'line', 'loop')],
    ['peak_fall peak_color', (i) => !waves(i) && !i.is('style', 'line', 'loop') && i.number('peak_hold') > 0],
    ['gap', (i) => i.is('style', 'bars', 'mirror', 'circle')],
    ['rounded', (i) => !i.is('style', 'loop')],
    ['line_width', (i) => i.is('style', 'line', 'loop')],
    ['inner_radius', (i) => i.is('style', 'circle', 'loop')],
  ],
  C2V_Stagger: [
    ['seed', (i) => i.is('order', 'random') && !i.text('times')],
    ['order', (i) => !i.text('times')],
    ['preset_duration easing', (i) => !i.is('preset', 'none')],
  ],
  C2V_TextAnimator: [
    ['amount', (i) => !i.is('preset', 'none')],
    ['seed', (i) => i.is('order', 'random') || i.is('preset', 'scramble')],
    ['characters', (i) => i.is('preset', 'scramble')],
    ['perspective space', (i) => i.is('preset', 'flip') || !!i.text('properties')],
  ],
  C2V_TextLayer: [
    ['caret_color caret_blink', (i) => !i.is('caret', 'none')],
    ['path_offset path_loop path_shift', (i) => !!i.text('path')],
    ['fit_width', (i) => !i.is('auto_fit', 'none')],
  ],
  C2V_TileSplit: [['seed', (i) => i.is('order', 'random')], ['exit_vary exit_easing', (i) => i.number('exit_at') > 0]],
  C2V_TimeRemap: [['speed reverse offset', (i) => !i.linked('curve')]],
  C2V_ValueMath: [
    ['a_value', (i) => !i.linked('a')],
    ['b', (i) => i.is('op', 'add', 'subtract', 'multiply')],
    ['b_value', (i) => i.is('op', 'add', 'subtract', 'multiply') && !i.linked('b')],
    ['in_min in_max out_min out_max', (i) => i.is('op', 'remap')],
    ['min max', (i) => i.is('op', 'clamp')],
    ['delay', (i) => i.is('op', 'delay')],
    ['period loop_start', (i) => i.is('op', 'loop')],
  ],
  C2V_VideoLayer: [
    ['src', (i) => !i.linked('video')],
    ['fps alpha', (i) => !i.linked('video') && /%0?\d*d/.test(i.text('src'))],
    ['volume', (i) => i.is('audio', true)],
    ['mask_video', (i) => !i.linked('mask')],
    ['mask_invert', (i) => i.linked('mask') || i.linked('mask_video')],
  ],
  C2V_WordTimings: [['index', (i) => !i.text('word')], ['occurrence', (i) => !!i.text('word')]],
}

const OPEN = Symbol('linked')

export interface NodeState { value: (name: string) => unknown; linked: (name: string) => boolean; source: (name: string) => string | undefined }

export function hiddenInputs (comfyClass: string, s: NodeState): Set<string> {
  const value = (name: string) => {
    if (s.linked(name)) throw OPEN
    return s.value(name)
  }
  const inputs: Inputs = {
    is: (name, ...values) => values.includes(value(name)),
    text: (name) => String(value(name) ?? '').trim(),
    number: (name) => Number(value(name) ?? 0),
    linked: s.linked,
    from: (name, type) => s.source(name) === type,
  }
  const out = new Set<string>()
  for (const [names, when] of SHOWN[comfyClass] ?? []) {
    let shown = true
    try {
      shown = when(inputs)
    } catch (e) {
      if (e !== OPEN) throw e
    }
    if (!shown) for (const n of names.split(' ')) if (!s.linked(n)) out.add(n)
  }
  return out
}
