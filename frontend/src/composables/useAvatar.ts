import { onScopeDispose, ref, shallowRef, watch } from 'vue'
import { uploadAvatar } from '../api/auth'
import { errorMessage } from '../api/client'
import { useAuth } from './useAuth'

/** 头像草稿仅存在于当前编辑组件；预览、上传与身份切换共享代次，迟到结果不会串账号。 */
export function useAvatar() {
  const auth = useAuth()
  const preview = ref('')
  const source = shallowRef<{ file: File; id: number } | null>(null)
  const rendering = ref(false)
  const ready = ref(false)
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
    source.value = null
    rendering.value = false
    ready.value = false
    draft = undefined
    preparing.value = false
    busy.value = false
    error.value = ''
    notice.value = ''
  }

  function previewPending() {
    if (!source.value || busy.value) return
    rendering.value = true
    ready.value = false
  }

  function previewFailed(message: string) {
    if (!source.value || busy.value) return
    draft = undefined
    ready.value = false
    rendering.value = false
    error.value = message
  }

  function applyPreview(value: string) {
    if (!source.value || busy.value) return
    try {
      const prefix = 'data:image/png;base64,'
      if (!value.startsWith(prefix)) throw new Error('头像预览格式有误，请重新选择图片')
      const bytes = Uint8Array.from(atob(value.slice(prefix.length)), character => character.charCodeAt(0))
      const previous = preview.value
      draft = new File([bytes], 'avatar.png', { type: 'image/png' })
      preview.value = URL.createObjectURL(draft)
      if (previous) URL.revokeObjectURL(previous)
      rendering.value = false
      ready.value = true
      error.value = ''
    } catch {
      previewFailed('无法生成头像预览，请重新选择图片')
    }
  }

  async function choose(file: File) {
    reset()
    const version = generation
    if (!['image/jpeg', 'image/png'].includes(file.type)) { error.value = '请选择 JPEG 或 PNG 图片'; return }
    if (file.size > 5 * 1024 * 1024) { error.value = '图片不能超过 5MB'; return }
    preparing.value = true
    let bitmap: ImageBitmap | undefined
    try {
      // 原图先校验格式与尺寸，随后交给裁剪库；预览和上传来自同一裁剪输出。
      bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
      if (version !== generation) return
      if (bitmap.width > 8192 || bitmap.height > 8192 || bitmap.width * bitmap.height > 16_000_000) {
        throw new Error('请选择不超过 1600 万像素的图片')
      }
      source.value = { file, id: version }
      rendering.value = true
    } catch (cause) {
      if (version === generation) error.value = cause instanceof DOMException ? '图片无法读取，请重新选择' : errorMessage(cause)
    } finally {
      bitmap?.close()
      if (version === generation) preparing.value = false
    }
  }

  async function save() {
    const userId = auth.user.value?.id
    if (!draft || !ready.value || rendering.value || busy.value || auth.state.value !== 'ready' || !userId) return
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
  return { preview, source, rendering, ready, preparing, busy, error, notice,
    choose, applyPreview, previewPending, previewFailed, save, reset }
}
