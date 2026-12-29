import texts from '../../locales/en/settings.json'
import { setting } from './app'

const EDITORS = {
  C2V_COMPOSITION_EDITOR: 'Composition',
  C2V_KEYFRAMES: 'Keyframes',
  C2V_EASING: 'Easing',
  C2V_FILL: 'Fill',
  C2V_PATH: 'Path',
  C2V_CODE: 'Code',
} as const

export type EditorType = keyof typeof EDITORS

export const EDITOR_SETTINGS = Object.values(EDITORS).map((name, i, all) => ({
  id: `Code2Video.Editors.${name}`,
  category: ['Code2Video', 'Editors', name],
  ...texts[`Code2Video_Editors_${name}`],
  type: 'boolean',
  defaultValue: false,
  sortOrder: all.length - i,
}))

export const MODEL_SCRIPTS = {
  id: 'Code2Video.ModelScripts',
  category: ['Code2Video', '3D applications', 'ModelScripts'],
  ...texts.Code2Video_ModelScripts,
  type: 'boolean',
  defaultValue: true,
} as const

export const MODEL_CACHE = {
  id: 'Code2Video.ModelCache',
  category: ['Code2Video', '3D applications', 'ModelCache'],
  ...texts.Code2Video_ModelCache,
  type: 'number',
  defaultValue: 10,
  attrs: { min: 1, step: 1 },
} as const

export function editorShown (type: EditorType): boolean {
  return setting(`Code2Video.Editors.${EDITORS[type]}`, false)
}
