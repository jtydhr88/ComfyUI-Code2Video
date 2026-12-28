import { computed, type Ref, ref, shallowRef, triggerRef, watch } from 'vue'

import type { Easing } from '../../core/easing'
import { type Key, sortKeys } from '../../core/keyframes'
import { dropKeyNotes, type KeyDoc, readKeyDoc, writeKeyDoc } from '../../core/keyNotes'

export function useKeyDoc (text: Ref<string>, defaultEasing: Ref<Easing | null>, write: (text: string, transient: boolean) => void) {
  const doc = shallowRef<KeyDoc>({ keys: [], notes: new WeakMap(), tail: [] })
  const error = ref<string | null>(null)
  const selected = ref<Set<number>>(new Set())
  let last: string | null = null

  function load (t: string) {
    try {
      doc.value = readKeyDoc(t)
      error.value = null
    } catch (e) {
      error.value = (e as Error).message
    }
    selected.value = new Set([...selected.value].filter((i) => i < doc.value.keys.length))
  }

  watch(text, (t) => { if (t !== last) { last = t; load(t) } }, { immediate: true })

  const keys = computed(() => [...doc.value.keys])

  function commit (transient: boolean) {
    last = writeKeyDoc(doc.value)
    triggerRef(doc)
    write(last, transient)
  }

  function sort () {
    const sel = [...selected.value].map((i) => doc.value.keys[i])
    doc.value.keys = sortKeys(doc.value.keys)
    selected.value = new Set(sel.map((k) => doc.value.keys.indexOf(k)).filter((i) => i >= 0))
  }

  function remove (indices: number[]) {
    const gone = indices.map((i) => doc.value.keys[i]).filter(Boolean)
    if (!gone.length || doc.value.keys.length - gone.length < 1) return
    dropKeyNotes(doc.value, gone)
    doc.value.keys = doc.value.keys.filter((k) => !gone.includes(k))
    selected.value = new Set()
    commit(false)
  }

  function insert (k: Key, at: number) {
    doc.value.keys.splice(at, 0, k)
    selected.value = new Set([at])
    commit(false)
  }

  function select (i: number | null, add = false) {
    if (i === null) { selected.value = new Set(); return }
    const next = new Set(add ? selected.value : [])
    if (add && next.has(i)) next.delete(i)
    else next.add(i)
    selected.value = next
  }

  return { doc, keys, error, selected, defaultEasing, commit, sort, remove, insert, select }
}

export type KeyDocState = ReturnType<typeof useKeyDoc>
