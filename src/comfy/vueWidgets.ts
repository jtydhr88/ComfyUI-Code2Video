import { type App, type Component, shallowRef } from 'vue'

import WidgetCode from '../vue/code/WidgetCode.vue'
import WidgetComposition from '../vue/composition/WidgetComposition.vue'
import WidgetEasing from '../vue/easing/WidgetEasing.vue'
import WidgetForm from '../vue/fields/WidgetForm.vue'
import WidgetPick from '../vue/fields/WidgetPick.vue'
import WidgetRows from '../vue/fields/WidgetRows.vue'
import WidgetTable from '../vue/fields/WidgetTable.vue'
import WidgetVector from '../vue/fields/WidgetVector.vue'
import WidgetFile from '../vue/file/WidgetFile.vue'
import WidgetFill from '../vue/fill/WidgetFill.vue'
import WidgetKeyframes from '../vue/keyframes/WidgetKeyframes.vue'
import WidgetParams from '../vue/params/WidgetParams.vue'
import WidgetPath from '../vue/path/WidgetPath.vue'
import type { WidgetSpec } from '../vue/widgetHost'
import { chain, type ComfyNode, type WidgetConstructor } from './app'
import { installComposition } from './composition'
import { fresh, neededHeight, refit } from './nodeSize'
import { editorShown, type EditorType } from './settings'
import { widgetApp } from './widgetApp'
import { createHost } from './widgetHost'

export interface VueWidgetDef { component: Component; native?: 'STRING' | 'COMBO'; minHeight: number; measured?: true; minWidth?: number; maxHeight?: number; serialize?: false; install?: (app: App, node: ComfyNode) => void }

const ALWAYS = ['C2V_FILL', 'C2V_PARAMS_FORM', 'C2V_FILE', 'C2V_FORM', 'C2V_ROWS', 'C2V_VECTOR', 'C2V_PICK', 'C2V_TABLE'] as const
export type WidgetType = EditorType | typeof ALWAYS[number]

const specOf = (type: WidgetType, spec: WidgetSpec): WidgetSpec => (type === 'C2V_FILL' && !editorShown(type) ? { ...spec, solid: true } : spec)

export const VUE_WIDGETS: Record<WidgetType, VueWidgetDef> = {
  C2V_PARAMS_FORM: { component: WidgetParams, minHeight: 150, measured: true, minWidth: 380 },
  C2V_FILE: { component: WidgetFile, minHeight: 24, maxHeight: 24 },
  C2V_FORM: { component: WidgetForm, minHeight: 24, measured: true, minWidth: 380 },
  C2V_ROWS: { component: WidgetRows, minHeight: 24, measured: true, minWidth: 360 },
  C2V_VECTOR: { component: WidgetVector, minHeight: 24, maxHeight: 24, minWidth: 320 },
  C2V_PICK: { component: WidgetPick, minHeight: 24, measured: true },
  C2V_TABLE: { component: WidgetTable, minHeight: 24, measured: true, minWidth: 360 },
  C2V_PATH: { component: WidgetPath, native: 'STRING', minHeight: 240, minWidth: 360 },
  C2V_CODE: { component: WidgetCode, native: 'STRING', minHeight: 280, minWidth: 420, maxHeight: 280 },
  C2V_FILL: { component: WidgetFill, minHeight: 24, maxHeight: 24 },
  C2V_EASING: { component: WidgetEasing, native: 'COMBO', minHeight: 24, maxHeight: 24 },
  C2V_KEYFRAMES: { component: WidgetKeyframes, native: 'STRING', minHeight: 300, minWidth: 460, maxHeight: 300 },
  C2V_COMPOSITION_EDITOR: { component: WidgetComposition, minHeight: 480, minWidth: 640, serialize: false, install: installComposition },
}

const always = (type: WidgetType): type is typeof ALWAYS[number] => (ALWAYS as readonly string[]).includes(type)

export function vueWidget (type: WidgetType, def: VueWidgetDef): WidgetConstructor {
  return (node, inputName, inputData, comfyApp) => {
    const spec = specOf(type, (inputData[1] ?? {}) as WidgetSpec)
    if (!always(type) && !editorShown(type)) {
      if (spec.easingText) return vueWidget('C2V_PICK', VUE_WIDGETS.C2V_PICK)(node, inputName, ['C2V_PICK', { ...spec, source: 'easings' }], comfyApp)
      return def.native && comfyApp.widgets[def.native](node, inputName, [def.native, { ...spec, type: def.native }], comfyApp)
    }
    const value = shallowRef<string | object>((spec.default as string | object | undefined) ?? '')
    const host = createHost(node, inputName, spec, () => widget.callback?.(value.value))
    let measured = false
    const { element, natural, unmount } = widgetApp({
      component: def.component, value, host, minHeight: def.minHeight, measured: def.measured,
      onResize: (now, before) => {
        refit(node, neededHeight(node) - now + before, measured || fresh.has(node))
        measured = true
      },
      install: def.install && ((app) => def.install!(app, node)),
    })
    const least = () => (def.measured ? natural.value : def.minHeight)
    const widget = node.addDOMWidget(inputName, type, element, {
      getValue: () => value.value,
      setValue: (v: string | object) => { value.value = v },
      getMinHeight: least,
      ...(def.maxHeight || def.measured ? { getMaxHeight: () => (def.measured ? least() : def.maxHeight!) } : {}),
      hideOnZoom: false,
      c2v: { type, spec, drawn: (height: number) => { natural.value = height } },
    } as Parameters<ComfyNode['addDOMWidget']>[3])
    if (def.serialize === false) {
      widget.serialize = false
      widget.options = { ...widget.options, serialize: false }
    }
    widget.onRemove = chain(widget.onRemove, unmount)
    return { widget, minWidth: def.minWidth, minHeight: def.minHeight }
  }
}

export function customWidgets () {
  return Object.fromEntries(Object.entries(VUE_WIDGETS).map(([type, def]) => [type, vueWidget(type as WidgetType, def)]))
}
