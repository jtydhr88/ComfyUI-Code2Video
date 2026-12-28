import { computed, customRef, ref } from 'vue'

import { widgetText } from '../vue/i18n'
import type { WidgetHost, WidgetSpec } from '../vue/widgetHost'
import { app as comfy, chain, checkState, type ComfyNode, setting, type Widget } from './app'
import { declared, previewClient, refreshCompositions } from './composition'
import { inputFiles, thumbnailUrl, uploadFile } from './files'
import { allFonts } from './forms'
import { downstreamOf, graphHost, promptIdOf, setWidgetValue, widgetOf } from './graph'
import { pickInPreview } from './pickPoint'
import { editorShown } from './settings'
import { choicesFor, fieldsFor, inputLabel } from './sources'

type Live<T> = Map<string, ReturnType<typeof ref<T>>>

export function createHost (node: ComfyNode, inputName: string, spec: WidgetSpec, commitOwn: () => void): WidgetHost {
  const links: Live<boolean> = new Map()
  const counts: Live<number> = new Map()
  const isLinked = (name: string) => {
    const i = node.inputs?.findIndex((x) => x.name === name) ?? -1
    return i >= 0 && node.isInputConnected(i)
  }
  const countOf = (group: string) => (node.inputs ?? []).filter((x, i) => x.name.startsWith(`${group}.`) && node.isInputConnected(i)).length
  const kept = <T>(all: Live<T>, name: string, read: (name: string) => T) => {
    let r = all.get(name)
    if (!r) { r = ref(read(name)) as ReturnType<typeof ref<T>>; all.set(name, r) }
    return r
  }
  const inputLinked = (name: string) => kept(links, name, isLinked) as WidgetHost['linked']
  let due = false
  const sync = () => {
    due = false
    for (const [n, r] of links) r.value = isLinked(n)
    for (const [n, r] of counts) r.value = countOf(n)
  }
  node.onConnectionsChange = chain(node.onConnectionsChange, () => {
    if (due || !links.size && !counts.size) return
    due = true
    queueMicrotask(sync)
  })
  queueMicrotask(sync)
  const sibling = <T>(name: string) => customRef<T | undefined>((track, trigger) => {
    let w: Widget | undefined
    const find = () => {
      if (!w) {
        w = widgetOf(node, name)
        if (w) w.callback = chain(w.callback, trigger)
      }
      return w
    }
    return {
      get: () => { track(); return find()?.value as T | undefined },
      set: (v) => {
        const x = find()
        if (x && x.value !== v) { setWidgetValue(node, x, v); trigger() }
      },
    }
  })
  const watched = new Map<string, ReturnType<typeof sibling>>()
  const follow = (names: string[]) => {
    for (const n of names) {
      if (!watched.has(n)) watched.set(n, sibling(n))
      void watched.get(n)!.value
    }
  }
  const warn = (summary: string) => comfy.extensionManager.toast.add({ severity: 'warn', summary, life: 6000 })
  return {
    nodeId: () => promptIdOf(node),
    comfyClass: node.comfyClass!,
    inputName,
    label: computed(() => inputLabel(node, inputName)),
    spec,
    linked: inputLinked(inputName),
    sibling,
    inputLinked,
    connected: (group) => kept(counts, group, countOf) as WidgetHost['connected'] extends (g: string) => infer R ? R : never,
    choices: (source, row) => choicesFor(node, source, row),
    fields: (source, row) => {
      follow(['effect', 'code', 'preset', 'transition'])
      void inputLinked('custom_effect').value
      return fieldsFor(node, source, row)
    },
    canPick: editorShown('C2V_COMPOSITION_EDITOR'),
    pickPoint: (from) => pickInPreview(node, from, (key) => warn(widgetText(String(setting('Comfy.Locale', 'en')), key))),
    param: (name) => declared.value[name],
    commit: () => { commitOwn(); checkState(); refreshCompositions(false) },
    preview: () => refreshCompositions(false),
    describe: async () => {
      const comp = downstreamOf(node, 'C2V_Composition')
      if (!comp) return null
      const prompt = await graphHost().getPrompt()
      const id = promptIdOf(comp)
      return prompt && id in prompt ? previewClient.describe(prompt, id) : null
    },
    frameUrl: (id, t, maxSide = 960) => previewClient.frameUrl(id, { t, max_side: maxSide }),
    files: inputFiles,
    fonts: allFonts,
    upload: uploadFile,
    thumbnail: thumbnailUrl,
    warn,
  }
}
