import type { ComfyExtension } from '@comfyorg/comfyui-frontend-types'

import { giveWidgets } from '../nodes/widgets'
import { api, app } from './app'
import { refreshCompositions } from './composition'
import { keepExact } from './exactNumbers'
import { listenForFilms } from './filmPage'
import { settleMatchTypes } from './matchTypes'
import { levels } from './graph'
import { followPresets } from './presetParams'
import { loadForms } from './forms'
import { followParticlePreset } from './particlePreset'
import { openAsSaved, opened } from './nodeSize'
import { showPromotedWidgets } from './promotedWidgets'
import { showReport } from './report'
import { EDITOR_SETTINGS, MODEL_CACHE, MODEL_SCRIPTS } from './settings'
import { followChoices } from './shownInputs'
import { customWidgets } from './vueWidgets'

app.registerExtension({
  name: 'Code2Video.Editors',
  settings: [...EDITOR_SETTINGS, MODEL_SCRIPTS, MODEL_CACHE] as unknown as ComfyExtension['settings'],
  getCustomWidgets: () => customWidgets(),
  beforeRegisterNodeDef (_type, def) {
    giveWidgets(def as Parameters<typeof giveWidgets>[0])
  },
  async beforeConfigureGraph (graph) {
    const names = [...new Set(JSON.stringify(graph).match(/c2v_[\w.-]+\.\w+/g) ?? [])]
    if (!names.length) return
    const r = await api.fetchApi('/code2video/example_media', { method: 'POST', body: JSON.stringify(names) })
    if (r.ok && (await r.json()).copied.length) await app.reloadNodeDefs()
  },
  nodeCreated (node) {
    openAsSaved(node)
    showPromotedWidgets(node)
    if (!node.comfyClass?.startsWith('C2V_')) return
    if (node.comfyClass === 'C2V_CheckComposition') showReport(node)
    followPresets(node)
    for (const w of node.widgets ?? []) if (w.options?.advanced) w.advanced = true
    keepExact(node)
    followParticlePreset(node)
    followChoices(node)
  },
  afterConfigureGraph () {
    settleMatchTypes()
    for (const { graph } of levels()) for (const n of graph.nodes) opened.add(n)
    refreshCompositions(false)
  },
  setup () {
    listenForFilms()
    void loadForms()
    api.addEventListener('graphChanged', () => refreshCompositions(false))
    api.addEventListener('executed', () => refreshCompositions(true))
    api.addEventListener('execution_success', () => refreshCompositions(true))
  },
})
