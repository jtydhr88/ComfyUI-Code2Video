import { mount } from '@vue/test-utils'
import { vi } from 'vitest'
import { type Component, ref } from 'vue'

import { createWidgetI18n } from '../../src/vue/i18n'
import { WIDGET_HOST, type WidgetHost } from '../../src/vue/widgetHost'

export function fakeHost (siblings: Record<string, unknown> = {}, spec: Record<string, unknown> = {}, comfyClass = 'C2V_Test', inputName = 'value') {
  const refs = new Map<string, ReturnType<typeof ref>>()
  const host: WidgetHost = {
    nodeId: () => '7',
    comfyClass,
    inputName,
    label: ref(inputName),
    spec,
    linked: ref(false),
    sibling: <T>(name: string) => {
      if (!refs.has(name)) refs.set(name, ref(siblings[name]))
      return refs.get(name) as never as ReturnType<typeof ref<T | undefined>>
    },
    inputLinked: () => ref(false),
    connected: () => ref(0),
    choices: vi.fn(async () => []),
    fields: () => [],
    canPick: true,
    pickPoint: vi.fn(async () => null),
    param: (name) => ({ white: '#ff3344' } as Record<string, unknown>)[name],
    commit: vi.fn(),
    preview: vi.fn(),
    describe: vi.fn(async () => null),
    frameUrl: () => '',
    files: vi.fn(async () => []),
    fonts: vi.fn(async () => ({ bundled: ['Inter'], installed: ['Segoe UI'] })),
    upload: vi.fn(async (f: File, folder: string) => (folder ? `${folder}/${f.name}` : f.name)),
    thumbnail: (path) => `/view/${path}`,
    warn: vi.fn(),
  }
  return { host, refs }
}

export function mountWidget (component: Component, modelValue: unknown, host: WidgetHost, language = 'en') {
  const wrapper = mount(component, {
    props: { modelValue, 'onUpdate:modelValue': (v: unknown) => wrapper.setProps({ modelValue: v }) },
    global: { plugins: [createWidgetI18n(language)], provide: { [WIDGET_HOST as symbol]: host } },
    attachTo: document.body,
  })
  return wrapper
}
