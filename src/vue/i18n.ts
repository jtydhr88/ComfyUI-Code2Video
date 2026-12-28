import type { App } from 'vue'
import { createI18n } from 'vue-i18n'

import { labelIn, type Texts } from '../core/fields'
import en from './locales/en.json'
import fields from './locales/fields.zh.json'
import owners from './locales/owners.zh.json'
import zh from './locales/zh.json'

const messages = { en, zh: { ...zh, fields: { ...zh.fields, ...fields }, owners } }

interface WidgetI18n { install: (app: App) => void; global: Texts }

export function createWidgetI18n (locale: string): WidgetI18n {
  const i18n: unknown = createI18n({
    legacy: false,
    locale: locale.startsWith('zh') ? 'zh' : 'en',
    fallbackLocale: 'en',
    messages,
  })
  return i18n as WidgetI18n
}

const shared = new Map<string, Texts>()

function texts (locale: string): Texts {
  if (!shared.has(locale)) shared.set(locale, createWidgetI18n(locale).global)
  return shared.get(locale)!
}

export const widgetText = (locale: string, key: string): string => texts(locale).t(key)

export const fieldLabel = (locale: string, name: string, owner?: string): string => labelIn(texts(locale), name, owner)
