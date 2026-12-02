import { onScopeDispose, ref, watch } from 'vue'
import { uploadAvatar } from '../api/auth'
import { errorMessage } from '../api/client'
import { useAuth } from './useAuth'

/** 头像草稿仅存在于当前编辑组件；预览、上传与身份切换共享代次，迟到结果不会串账号。 */
export function useAvatar() {
  const auth = useAuth()
  const preview = ref('')
  const preparing = ref(false)
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  let draft: File | undefined
  let request: AbortController | undefined
  let generation = 0

  function reset() {
    generation++
    request?.abort()
    request = undefined
    if (preview.value) URL.revokeObjectURL(preview.value)
    preview.value = ''
    draft = undefined
    preparing.value = false
    busy.value = false
    error.value = ''
    notice.value = ''
  }

  async function choose(file: File) {
    reset()
    const version = generation
    if (!['image/jpeg', 'image/png'].includes(file.type)) { error.value = '请选择 JPEG 或 PNG 图片'; return }
    if (file.size > 5 * 1024 * 1024) { error.value = '图片不能超过 5MB'; return }
    preparing.value = true
    let bitmap: ImageBitmap | undefined
    try {
      // 浏览器按照片方向解码，预览和实际上传用同一份居中裁切图片。
      bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
      if (version !== generation) return
      if (bitmap.width > 8192 || bitmap.height > 8192 || bitmap.width * bitmap.height > 16_000_000) {
        throw new Error('请选择不超过 1600 万像素的图片')
      }
      const canvas = document.createElement('canvas')
      canvas.width = canvas.height = 256
      const drawing = canvas.getContext('2d')
      if (!drawing) throw new Error('无法处理图片，请重新选择')
      const side = Math.min(bitmap.width, bitmap.height)
      drawing.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, 256, 256)
      const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob(value => value ? resolve(value) : reject(new Error('无法处理图片')), 'image/png'))
      if (version !== generation) return
      draft = new File([blob], 'avatar.png', { type: 'image/png' })
      preview.value = URL.createObjectURL(blob)
    } catch (cause) {
      if (version === generation) error.value = cause instanceof DOMException ? '图片无法读取，请重新选择' : errorMessage(cause)
    } finally {
      bitmap?.close()
      if (version === generation) preparing.value = false
    }
  }

  async function save() {
    const userId = auth.user.value?.id
    if (!draft || busy.value || auth.state.value !== 'ready' || !userId) return
    const version = generation
    request = new AbortController()
    busy.value = true
    error.value = ''
    try {
      const account = await uploadAvatar(draft, request.signal)
      if (version !== generation || auth.user.value?.id !== userId || auth.state.value !== 'ready') return
      auth.applyAccount(account)
      reset()
      notice.value = '头像已保存'
    } catch (cause) {
      if (version !== generation) return
      auth.handleAuthError(cause)
      if (version === generation) error.value = errorMessage(cause)
    } finally { if (version === generation) busy.value = false }
  }

  watch([() => auth.user.value?.id, () => auth.state.value], reset)
  onScopeDispose(reset)
  return { preview, preparing, busy, error, notice, choose, save, reset }
}
