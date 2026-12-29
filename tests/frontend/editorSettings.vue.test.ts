import { beforeEach, describe, expect, it, vi } from 'vitest'

import catalogue from '../../docs/agent/catalogue.json'
import zh from '../../locales/zh/settings.json'

const { settings, core } = vi.hoisted(() => ({ settings: {} as Record<string, boolean>, core: { widgets: {} as Record<string, unknown> } }))
vi.mock('../../src/comfy/app', () => ({
  app: core,
  api: {},
  chain: (a: ((...x: unknown[]) => void) | undefined, b: (...x: unknown[]) => void) => (...x: unknown[]) => { a?.(...x); b(...x) },
  checkState: () => {},
  setting: (id: string, fallback: unknown) => settings[id] ?? fallback,
}))

import type { ComfyApp, ComfyNode, Widget } from '../../src/comfy/app'
import { openAsSaved, refit } from '../../src/comfy/nodeSize'
import { EDITOR_SETTINGS, MODEL_CACHE, MODEL_SCRIPTS } from '../../src/comfy/settings'
import { customWidgets, VUE_WIDGETS } from '../../src/comfy/vueWidgets'

const VALUES: Record<string, string> = {
  C2V_PATH: 'M 0 0 L 1 1',
  C2V_CODE: 'void main() {\n  gl_FragColor = vec4(1.);\n}',
  C2V_FILL: '{"type": "linear", "stops": [[0, "#f00"], [1, "#00f"]]}',
  C2V_EASING: 'easeOutBack',
  C2V_KEYFRAMES: '0: 0 # start\n1: 1',
}
const NAME: Record<string, string> = { C2V_COMPOSITION_EDITOR: 'Composition', C2V_KEYFRAMES: 'Keyframes', C2V_EASING: 'Easing', C2V_FILL: 'Fill', C2V_PATH: 'Path', C2V_CODE: 'Code' }

function plain (type: string) {
  return vi.fn((node: ComfyNode, name: string, [, spec]: [string, Record<string, unknown>?]) => {
    if (spec?.type !== type) throw new Error(`Invalid input data: ${String(spec?.type)}`)
    const widget: Widget = { name, type, value: spec.default, options: {} }
    node.widgets!.push(widget)
    return { widget }
  })
}

function make (type: string, more: Record<string, unknown> = {}) {
  const node = {
    id: 1, comfyClass: 'C2V_Test', widgets: [] as Widget[], inputs: [], size: [640, 120], isInputConnected: () => false,
    computeSize: () => [640, 188], setDirtyCanvas () {}, setSize (s: number[]) { node.size = s },
    addDOMWidget (name: string, t: string, element: HTMLElement, options: { getValue: () => unknown; setValue: (v: unknown) => void }) {
      const widget = { name, type: t, element, options, get value () { return options.getValue() }, set value (v) { options.setValue(v) } }
      node.widgets.push(widget as unknown as Widget)
      return widget
    },
  }
  const spec = { type, widgetType: type, default: '', options: ['linear', 'easeOutBack'], multiline: true, ...more }
  const made = customWidgets()[type](node as unknown as ComfyNode, 'value', [type, spec], core as ComfyApp)
  return { node, widget: made?.widget }
}

beforeEach(() => {
  for (const k of Object.keys(settings)) delete settings[k]
  core.widgets = { STRING: plain('STRING'), COMBO: plain('COMBO') }
})

describe('editor settings', () => {
  it('no widget type is the type of a socket', () => {
    const sockets = new Set(catalogue.nodes.flatMap((n) => n.outputs.map((o) => o.type)))
    expect(sockets).toContain('C2V_PARAMS')
    expect(Object.keys(VUE_WIDGETS).filter((t) => sockets.has(t))).toEqual([])
  })

  it('has one boolean per editor, off by default, translated', () => {
    expect(EDITOR_SETTINGS.map((s) => s.id).sort()).toEqual(Object.keys(VUE_WIDGETS).filter((t) => t in NAME).map((t) => `Code2Video.Editors.${NAME[t]}`).sort())
    for (const s of EDITOR_SETTINGS) {
      expect(s).toMatchObject({ type: 'boolean', defaultValue: false, name: expect.any(String), tooltip: expect.any(String) })
      expect(zh).toHaveProperty(s.id.replaceAll('.', '_'))
    }
  })

  it('scripts in 3D applications are on by default, translated', () => {
    expect(MODEL_SCRIPTS).toMatchObject({ id: 'Code2Video.ModelScripts', type: 'boolean', defaultValue: true, name: expect.any(String), tooltip: expect.any(String) })
    expect(zh).toHaveProperty('Code2Video_ModelScripts')
  })

  it('the space for converted models is a number of GB, translated', () => {
    expect(MODEL_CACHE).toMatchObject({ id: 'Code2Video.ModelCache', type: 'number', defaultValue: 10, name: expect.any(String), tooltip: expect.any(String) })
    expect(zh).toHaveProperty('Code2Video_ModelCache')
  })

  it.each(Object.keys(VALUES).filter((t) => t !== 'C2V_FILL'))('%s off: the native widget holds the value, no editor element', (type) => {
    const { widget, node } = make(type)
    expect(widget!.type).toBe(type === 'C2V_EASING' ? 'COMBO' : 'STRING')
    expect(widget!.element).toBeUndefined()
    expect(node.widgets).toHaveLength(1)
    widget!.value = VALUES[type]
    expect(widget!.value).toBe(VALUES[type])
  })

  it('the Composition panel adds no widget when off', () => {
    expect(make('C2V_COMPOSITION_EDITOR').node.widgets).toEqual([])
  })

  it.each(Object.keys(VALUES))('%s on: the editor mounts when it is shown and keeps the value', async (type) => {
    settings[`Code2Video.Editors.${NAME[type]}`] = true
    const { widget } = make(type)
    widget!.value = VALUES[type]
    await Promise.resolve()
    expect(widget!.element!.childElementCount).toBe(0)
    document.body.append(widget!.element!)
    await Promise.resolve()
    expect(widget!.element!.childElementCount).toBeGreaterThan(0)
    expect(widget!.value).toBe(VALUES[type])
    widget!.onRemove?.()
  })

  it.each(['C2V_PARAMS_FORM', 'C2V_FORM', 'C2V_ROWS', 'C2V_VECTOR', 'C2V_PICK', 'C2V_TABLE'])('%s is there whatever the settings are', (type) => {
    const { widget } = make(type)
    expect(widget!.type).toBe(type)
    widget!.value = 'typed'
    expect(widget!.value).toBe('typed')
    widget!.onRemove?.()
  })

  it('a file input has its picker whatever the settings are, and keeps any value', async () => {
    const { widget } = make('C2V_FILE')
    expect(widget!.type).toBe('C2V_FILE')
    for (const v of ['', 'input:a.png', 'plates/frame_%04d.png', 'sha256:ab.png', 'x.png [output]']) {
      widget!.value = v
      expect(widget!.value).toBe(v)
    }
    await Promise.resolve()
    widget!.onRemove?.()
  })

  it('an easing typed as text is a list of the curves that takes any text', () => {
    const made = make('C2V_EASING', { easingText: true }).widget!
    expect(made.type).toBe('C2V_PICK')
    expect((made.options as { c2v?: { spec: unknown } }).c2v!.spec).toMatchObject({ source: 'easings' })
    for (const v of ['easeOutBack', 'spring(170, 12)', 'cubic-bezier(0.1, 0, 0.2, 1)']) {
      made.value = v
      expect(made.value).toBe(v)
    }
    made.onRemove?.()
    settings['Code2Video.Editors.Easing'] = true
    expect(make('C2V_EASING', { easingText: true }).widget!.type).toBe('C2V_EASING')
  })

  it('a workflow opens with its sizes, a change after that fits the node', () => {
    const { node } = make('C2V_PATH')
    node.widgets[0].options = { getMinHeight: () => 200 } as never
    openAsSaved(node as unknown as ComfyNode)
    ;(node as unknown as ComfyNode).onConfigure!({} as never)
    refit(node as unknown as ComfyNode, 100)
    expect(node.size).toEqual([640, 120])
    node.widgets[0].callback!('x')
    refit(node as unknown as ComfyNode, 100)
    expect(node.size[1]).toBeGreaterThan(200)
  })

  it('one setting does not turn on another editor', () => {
    settings['Code2Video.Editors.Easing'] = true
    expect(make('C2V_EASING').widget!.type).toBe('C2V_EASING')
    expect(make('C2V_PATH').widget!.type).toBe('STRING')
  })

  it('a colour has its picker with the settings off; the gradient editor comes with its setting', () => {
    const solid = () => (make('C2V_FILL').widget!.options as { c2v?: { spec: { solid?: boolean } } }).c2v!.spec.solid
    expect(solid()).toBe(true)
    settings['Code2Video.Editors.Fill'] = true
    expect(solid()).toBeUndefined()
  })
})
