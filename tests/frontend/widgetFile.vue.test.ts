import { flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import { withFile } from '../../src/core/fileRef'
import WidgetFile from '../../src/vue/file/WidgetFile.vue'
import { fakeHost, mountWidget } from './widgetHost'

const IMAGE = { files: 'image', accept: '.png,.jpg', folder: '' }

function open (spec: Record<string, unknown>, value = '') {
  const { host } = fakeHost({}, spec, 'C2V_Test', 'src')
  return { host, w: mountWidget(WidgetFile, value, host) }
}

async function choose (w: ReturnType<typeof open>['w'], ...names: string[]) {
  const picker = w.get('[data-part="file-picker"]')
  Object.defineProperty(picker.element, 'files', { value: names.map((n) => new File(['x'], n)), configurable: true })
  await picker.trigger('change')
  await flushPromises()
}

describe('WidgetFile', () => {
  it.each(['', 'a.png', 'input:sub/a.png', 'output:b.png', 'b.png [output]', 'sha256:ab12.png', 'plates/frame_%04d.png'])('shows %j as it is', (v) => {
    const { host, w } = open(IMAGE, v)
    expect((w.get('[data-part="file-text"]').element as HTMLInputElement).value).toBe(v)
    expect(w.props('modelValue')).toBe(v)
    expect(host.commit).not.toHaveBeenCalled()
  })

  it('the upload button opens the file picker, and the file is uploaded and selected as one edit', async () => {
    const { host, w } = open(IMAGE, 'old.png')
    const click = vi.spyOn(w.get('[data-part="file-picker"]').element as HTMLInputElement, 'click')
    await w.get('[data-part="file-upload"]').trigger('click')
    expect(click).toHaveBeenCalledOnce()
    await choose(w, 'new.jpg')
    expect(w.props('modelValue')).toBe('new.jpg')
    expect(host.commit).toHaveBeenCalledTimes(1)
  })

  it('a font goes to the fonts folder and is selected as an option of the combo', async () => {
    const { w } = open({ files: 'font', accept: '.ttf', folder: 'fonts', options: ['Inter', 'input:fonts/Old.ttf'] }, 'Inter')
    await choose(w, 'Brand.ttf')
    expect(w.props('modelValue')).toBe('input:fonts/Brand.ttf')
  })

  it('a model picked with the files beside it keeps them together', async () => {
    const { host, w } = open({ files: 'model', accept: '.glb,.gltf', folder: '3d' })
    await choose(w, 'robot.bin', 'robot.gltf', 'skin.png')
    expect(w.props('modelValue')).toBe('3d/robot/robot.gltf')
    expect(vi.mocked(host.upload).mock.calls.map(([, folder]) => folder)).toEqual(['3d/robot', '3d/robot', '3d/robot'])
  })

  it('a list input takes several files', async () => {
    const { w } = open({ files: 'any', accept: '', folder: '', many: true }, 'a.png')
    await choose(w, 'b.png', 'a.png')
    expect(w.props('modelValue')).toBe('a.png, b.png')
    expect(withFile('a.png\ninput:b.png', 'b.png', true)).toBe('a.png')
  })

  it('a file of another kind or a failed upload leaves the value and says why', async () => {
    const { host, w } = open(IMAGE, 'old.png')
    await choose(w, 'song.wav')
    expect(host.warn).toHaveBeenLastCalledWith('Pick a file of this kind: .png .jpg')
    vi.mocked(host.upload).mockRejectedValueOnce(new Error('413 Too large'))
    await choose(w, 'big.png')
    expect(host.warn).toHaveBeenLastCalledWith('Upload failed: 413 Too large')
    expect(w.props('modelValue')).toBe('old.png')
    expect(host.commit).not.toHaveBeenCalled()
  })
})
