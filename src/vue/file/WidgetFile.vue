<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { accepts, fileRefs, inputPath, withFile } from '../../core/fileRef'
import Icon from '../common/Icon.vue'
import OptionPopover from '../common/OptionPopover.vue'
import { field, iconBtn, label } from '../common/ui'
import { useWidgetHost } from '../widgetHost'

const modelValue = defineModel<string>({ default: '' })
const host = useWidgetHost()
const { t } = useI18n()
const { files: kind, accept, folder, many = false, plain = false } = host.spec as { files: string; accept: string; folder: string; many?: boolean; plain?: boolean }
const fonts = kind === 'font'
const choices = ((host.spec.options ?? []) as string[]).filter((o) => !o.startsWith('input:'))
const picker = useTemplateRef<HTMLInputElement>('picker')
const found = ref<string[]>([])
const uploading = ref(false)
const draft = ref<string | null>(null)

const text = computed(() => String(modelValue.value ?? ''))
const chosen = computed(() => new Set(fileRefs(text.value, many).map(inputPath)))
const shown = computed(() => [...choices, ...found.value])

function set (v: string) {
  if (v === text.value) return
  modelValue.value = v
  host.commit()
}

function commitDraft () {
  if (draft.value === null) return
  set(draft.value.trim())
  draft.value = null
}

async function refresh () {
  try {
    const files = await host.files(kind)
    if (!fonts) found.value = files
    else {
      const { bundled, installed } = await host.fonts()
      found.value = [...plain && !choices.length ? bundled : [], ...files, ...installed.map((f) => (plain ? f : `system: ${f}`))]
    }
  } catch (e) {
    host.warn(t('file.listFailed', { reason: (e as Error).message }))
  }
}

function pick (ref: string) {
  set(withFile(text.value, ref, many))
}

async function upload () {
  const files = [...picker.value?.files ?? []]
  const main = files.find((f) => accepts(accept, f.name))
  picker.value!.value = ''
  if (!files.length) return
  if (!main) return host.warn(t('file.wrongKind', { accept: accept.replaceAll(',', ' ') }))
  const at = kind === 'model' && files.length > 1 ? `${folder}/${main.name.replace(/\.\w+$/, '')}` : folder
  uploading.value = true
  try {
    let v = text.value
    for (const f of files) {
      const path = await host.upload(f, at)
      if (many ? !fileRefs(v, true).map(inputPath).includes(path) : f === main) v = withFile(v, fonts ? `input:${path}` : path, many)
    }
    set(v)
  } catch (e) {
    host.warn(t('file.uploadFailed', { reason: (e as Error).message }))
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <div :class="[field, 'cv:pr-1']" data-part="widget-c2v-file" @pointerdown.stop>
    <OptionPopover
      :options="shown"
      :chosen="(f) => chosen.has(inputPath(f))"
      :disabled="host.linked.value"
      :keep-open="many"
      :title="$t(fonts ? 'file.fonts' : 'file.list')"
      :empty="$t('file.empty')"
      @open="refresh"
      @pick="pick"
    >
      <span :class="[label, 'cv:shrink-0']">{{ host.label.value }}</span>
      <input
        :value="draft ?? text"
        :readonly="host.linked.value || fonts"
        :placeholder="$t('file.none')"
        :title="text"
        :aria-label="host.inputName"
        spellcheck="false"
        class="cv:min-w-0 cv:flex-1 cv:border-0 cv:bg-transparent cv:p-0 cv:text-right cv:text-ellipsis cv:text-foreground cv:outline-none cv:placeholder:text-muted-foreground"
        data-part="file-text"
        @input="draft = ($event.target as HTMLInputElement).value"
        @keydown.stop
        @keydown.enter="($event.target as HTMLInputElement).blur()"
        @keydown.esc="draft = null; ($event.target as HTMLInputElement).blur()"
        @blur="commitDraft"
        @pointerdown.capture.stop
      >
      <template #option="{ option }">
        <img v-if="kind === 'image' || kind === 'surroundings' && !/\.(hdr|exr)$/i.test(option)" :src="host.thumbnail(option)" alt="" loading="lazy" class="cv:size-6 cv:shrink-0 cv:rounded-sm cv:object-cover">
        <span class="cv:min-w-0 cv:flex-1 cv:truncate" :style="fonts && !option.startsWith('input:') ? { fontFamily: `'${option.replace('system: ', '')}'` } : undefined">{{ option }}</span>
      </template>
    </OptionPopover>
    <button
      type="button"
      :disabled="host.linked.value || uploading"
      :class="iconBtn"
      :aria-label="$t('file.upload')"
      :aria-busy="uploading"
      :title="$t('file.upload')"
      data-part="file-upload"
      @click="picker?.click()"
    >
      <Icon name="upload" :class="uploading && 'cv:animate-pulse'" />
    </button>
    <input ref="picker" type="file" hidden :accept="kind === 'model' ? undefined : accept" :multiple="many || kind === 'model'" data-part="file-picker" @change="upload">
  </div>
</template>
