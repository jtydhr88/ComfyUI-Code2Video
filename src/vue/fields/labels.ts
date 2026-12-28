import { useI18n } from 'vue-i18n'

import { type Field, labelIn, UNITS } from '../../core/fields'

export function useLabels () {
  const { t, te, locale } = useI18n()
  const labelOf = (f: Pick<Field, 'name' | 'label' | 'owner'>) => f.label ?? labelIn({ t, te }, f.name, f.owner)
  const unitOf = (f: Field) => (f.unit === 'h' ? t('field.height_unit') : UNITS[f.unit ?? ''])
  const hintOf = (f: Field) => {
    const range = f.min !== undefined && f.max !== undefined ? `${f.min} – ${f.max}` : ''
    const start = f.default !== undefined && f.default !== null && f.type !== 'form' ? t('field.default', { value: typeof f.default === 'string' ? f.default : JSON.stringify(f.default) }) : ''
    return [f.tip || (locale.value === 'en' && f.doc), [f.name, range, start].filter(Boolean).join(' · ')].filter(Boolean).join('\n')
  }
  return { labelOf, unitOf, hintOf }
}
