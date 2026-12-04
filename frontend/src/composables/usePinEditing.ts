import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { errorMessage } from '../api/client'
import { useAuth } from './useAuth'
import { pinImageSource } from '../api/publicMap'
import type { MapPin } from '../types/publicMap'
import {
  createPin, deletePin, normalizeCoordinates, updatePin,
  validatePinCoordinates, validatePinDescription, validatePinImage, validatePinName, type PinWrite,
} from '../api/pinEditing'
import type { PinCoordinates, PinEditingTarget, PinFields } from '../types/pinEditing'

/** 编辑流程的三个阶段：idle 不编辑，placing 等在地图上点位置，editing 在表单里确认。 */
export type PinEditingPhase = 'idle' | 'placing' | 'editing'

interface Options {
  /** 当前地图 ID；编辑期间切换地图时丢弃旧结果。 */
  mapId: () => string
  /** 写入成功后的回调，由地图页面刷新详情并保持选中状态。 */
  onSaved: (pin: MapPin, kind: 'create' | 'edit') => void
  onDeleted: (pinId: string) => void
}

/**
 * 图钉编辑状态独立于浮窗，窗口缩放导致外框重建时继续保留表单草稿。
 */
export function usePinEditing({ mapId, onSaved, onDeleted }: Options) {
  const auth = useAuth()
  const phase = ref<PinEditingPhase>('idle')
  const target = shallowRef<PinEditingTarget | null>(null)
  const coordinates = shallowRef<PinCoordinates | null>(null)
  const fields = ref<PinFields>({ name: '', description: '' })
  const imageFile = shallowRef<File>()
  const previewUrl = ref('')
  const savedImage = ref('')
  const removeImage = ref(false)
  const imageError = ref('')
  const imagePreview = computed(() => previewUrl.value || (removeImage.value ? '' : savedImage.value))
  const confirmingDelete = ref(false)
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  // 进入编辑时记住地图；请求返回后地图已换走，结果不再影响新地图。
  let editingMapId = ''

  function clearMessages() {
    error.value = ''
    notice.value = ''
  }

  function releasePreview() {
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
    imageFile.value = undefined
  }
  onScopeDispose(releasePreview)

  function close() {
    editingMapId = ''
    phase.value = 'idle'
    target.value = null
    coordinates.value = null
    fields.value = { name: '', description: '' }
    releasePreview()
    savedImage.value = ''
    removeImage.value = false
    imageError.value = ''
    confirmingDelete.value = false
  }

  function discard() {
    close()
    clearMessages()
  }
  watch(mapId, discard, { flush: 'sync' })

  function cancel() {
    if (busy.value) return
    // 取消只放弃本次编辑，上一次的成功提示继续保留给用户看。
    error.value = ''
    close()
  }

  function startPlacing() {
    if (busy.value) return
    discard()
    editingMapId = mapId()
    phase.value = 'placing'
  }

  /** 地图上点选位置后进入表单；坐标先收进合法范围再显示。 */
  function placeAt(point: PinCoordinates) {
    if (phase.value !== 'placing') return
    coordinates.value = normalizeCoordinates(point)
    target.value = { kind: 'create' }
    phase.value = 'editing'
  }

  function startEditing(pin: MapPin) {
    if (busy.value) return
    discard()
    editingMapId = mapId()
    target.value = { kind: 'edit', pinId: pin.id }
    coordinates.value = { longitude: pin.longitude, latitude: pin.latitude }
    fields.value = { name: pin.name, description: pin.description ?? '' }
    savedImage.value = pinImageSource(pin.imageUrl)
    phase.value = 'editing'
  }

  /** 拖动虚线圆环时同步坐标；拖动中不触发校验错误，只做范围收敛。 */
  function moveTo(point: PinCoordinates) {
    if (phase.value !== 'editing') return
    coordinates.value = normalizeCoordinates(point)
  }

  function chooseImage(file: File) {
    if (busy.value || phase.value !== 'editing') return
    imageError.value = ''
    try {
      validatePinImage(file)
      releasePreview()
      previewUrl.value = URL.createObjectURL(file)
      imageFile.value = file
      removeImage.value = false
    } catch (cause) {
      imageError.value = errorMessage(cause)
    }
  }

  function clearImage() {
    if (busy.value || phase.value !== 'editing') return
    releasePreview()
    imageError.value = ''
    removeImage.value = Boolean(savedImage.value)
  }

  async function save() {
    if (busy.value || phase.value !== 'editing' || !target.value || !coordinates.value) return
    if (auth.state.value !== 'ready' || !auth.user.value) {
      error.value = '登录状态已失效，请重新登录后再保存。'
      return
    }
    const currentMapId = mapId()
    if (currentMapId !== editingMapId) { close(); return }
    let payload: PinWrite
    try {
      const { name, description } = fields.value
      payload = {
        name: validatePinName(name),
        description: validatePinDescription(description),
        removeImage: removeImage.value,
        ...validatePinCoordinates(coordinates.value.longitude, coordinates.value.latitude),
      }
    } catch (cause) {
      error.value = errorMessage(cause)
      return
    }
    busy.value = true
    error.value = ''
    notice.value = ''
    const editing = target.value
    try {
      const result = editing.kind === 'create'
        ? await createPin(currentMapId, payload, imageFile.value)
        : await updatePin(currentMapId, editing.pinId, payload, imageFile.value)
      if (editingMapId !== currentMapId) return
      close()
      notice.value = editing.kind === 'create' ? '图钉已添加。' : '图钉已保存。'
      onSaved(result, editing.kind === 'create' ? 'create' : 'edit')
    } catch (cause) {
      if (editingMapId !== currentMapId) return
      error.value = errorMessage(cause)
      auth.handleAuthError(cause)
    } finally {
      busy.value = false
    }
  }

  async function remove() {
    if (busy.value || !target.value || target.value.kind !== 'edit') return
    if (auth.state.value !== 'ready' || !auth.user.value) {
      error.value = '登录状态已失效，请重新登录后再删除。'
      return
    }
    const currentMapId = mapId()
    if (currentMapId !== editingMapId) { close(); return }
    const pinId = target.value.pinId
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      await deletePin(currentMapId, pinId)
      if (editingMapId !== currentMapId) return
      close()
      notice.value = '图钉已删除。'
      onDeleted(pinId)
    } catch (cause) {
      if (editingMapId !== currentMapId) return
      error.value = errorMessage(cause)
      auth.handleAuthError(cause)
    } finally {
      busy.value = false
    }
  }

  return {
    phase, target, coordinates, fields, confirmingDelete, busy, error, notice, imagePreview, imageError,
    startPlacing, placeAt, startEditing, moveTo, chooseImage, clearImage, cancel, discard, save, remove,
  }
}
