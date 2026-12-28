import { useWindowFocus } from '@vueuse/core'
import { effectScope, watch } from 'vue'

import { api, type GraphJson } from './app'
import { applySteps, openTab, readTab, showTab, type Steps, type Tab } from './filmTab'

type Command = { id: string } & (
  | { op: 'read'; film?: string }
  | { op: 'show'; film: string; was: string | null; name: string }
  | { op: 'open'; title: string; graph: GraphJson }
  | ({ op: 'apply' } & Steps))

const post = (path: string, body: unknown) =>
  api.fetchApi(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

function run (c: Command): Promise<Tab> {
  if (c.op === 'apply') return applySteps(c)
  if (c.op === 'open') return openTab(c.title, c.graph)
  return c.op === 'show' ? showTab(c.film, c.was, c.name) : readTab(c.film)
}

export function listenForFilms (): void {
  effectScope(true).run(() => {
    const focused = useWindowFocus()
    let told = ''
    const tell = () => {
      if (!api.clientId) return
      told = api.clientId
      void post('/code2video/page', { sid: told, focused: focused.value })
    }
    watch(focused, tell)
    api.addEventListener('status', () => { if (api.clientId !== told) tell() })
    api.addEventListener('reconnected', tell)
    tell()
    let last: Promise<unknown> = Promise.resolve()
    api.addCustomEventListener('code2video-page', (e) => {
      const c = e.detail as Command
      last = last.then(async () => {
        const answer = await run(c).then((result) => ({ ok: true, result }), (err: unknown) => ({ ok: false, error: err instanceof Error ? err.message : String(err) }))
        await post('/code2video/page/answer', { command_id: c.id, ...answer })
      })
    })
  })
}
