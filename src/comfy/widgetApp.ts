import { useResizeObserver } from '@vueuse/core'
import { type App, type Component, createApp, h, type Ref, ref, useTemplateRef, watch } from 'vue'

import { createWidgetI18n } from '../vue/i18n'
import css from '../vue/style.css?inline'
import { WIDGET_HOST, type WidgetHost } from '../vue/widgetHost'
import { setting } from './app'

const TAG = 'c2v-widget'

class WidgetElement extends HTMLElement {
  shown?: () => void
  connectedCallback () {
    this.shown?.()
    this.shown = undefined
  }
}

function injectCss (): void {
  if (document.getElementById('c2v-vue-style')) return
  const tag = document.createElement('style')
  tag.id = 'c2v-vue-style'
  tag.textContent = css
  document.head.appendChild(tag)
}

export interface MountedWidget { element: HTMLElement; natural: Ref<number>; unmount: () => void }

export interface WidgetAppOptions {
  component: Component
  value: { value: string | object }
  host: WidgetHost
  minHeight: number
  measured?: boolean
  onResize?: (now: number, before: number) => void
  install?: (app: App) => void
}

export function widgetApp ({ component, value, host, minHeight, measured, onResize, install }: WidgetAppOptions): MountedWidget {
  injectCss()
  if (!customElements.get(TAG)) customElements.define(TAG, WidgetElement)
  const element = document.createElement(TAG) as WidgetElement
  element.className = 'c2v-vue-widget'
  element.style.cssText = `display:flex;flex-direction:column;width:100%;min-height:${measured ? 24 : minHeight}px;`
  const natural = ref(minHeight)
  const app = createApp({
    setup () {
      if (!measured) return {}
      const box = useTemplateRef<HTMLElement>('box')
      useResizeObserver(box, () => { if (box.value?.offsetHeight) natural.value = box.value.offsetHeight })
      if (onResize) watch(natural, onResize)
      return {}
    },
    render () {
      const inner = h(component, { modelValue: value.value, 'onUpdate:modelValue': (v: string | object) => { value.value = v } })
      return measured ? h('div', { ref: 'box', style: 'display:flex;flex-direction:column;flex:none;width:100%' }, [inner]) : inner
    },
  })
  app.provide(WIDGET_HOST, host)
  install?.(app)
  app.use(createWidgetI18n(String(setting('Comfy.Locale', 'en'))))
  let live = true, mounted = false
  element.shown = () => queueMicrotask(() => {
    if (!live) return
    app.mount(element)
    mounted = true
  })
  return {
    element,
    natural,
    unmount: () => {
      live = false
      if (mounted) app.unmount()
    },
  }
}
