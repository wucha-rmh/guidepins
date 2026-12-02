<script setup lang="ts">
import { nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import AvatarCropper from '@sakhnovkrg/vue-avatar-cropper'
import '@sakhnovkrg/vue-avatar-cropper/dist/index.css'
import '../styles/components/LibraryAvatarCropper.css'

// 适配库的公开方法与裁剪事件；取景、边界和缩放交给库，不再维护自研坐标算法。
const props = defineProps<{ file: File; disabled: boolean }>()
const emit = defineEmits<{ cropped: [value: string]; pending: []; failed: [message: string] }>()
const cropper = ref<InstanceType<typeof AvatarCropper> | null>(null)
const loaded = ref(false)
let active = true
let dragging = false
let frame: number | undefined

function preview() {
  if (!active || !loaded.value || props.disabled) return
  emit('pending')
  if (frame !== undefined) return
  // 库的裁剪为同步 PNG 输出，交互每帧最多生成一次，不轮询组件内部状态。
  frame = requestAnimationFrame(() => {
    frame = undefined
    if (!active || props.disabled) return
    try {
      if (!cropper.value?.cropImage()) emit('failed', '无法生成头像预览，请重新选择图片')
    } catch {
      emit('failed', '无法生成头像预览，请重新选择图片')
    }
  })
}
async function imageLoaded(event: Event) {
  if (!(event.target instanceof HTMLImageElement)) return
  // load 在捕获阶段被观察；等库自己的图片加载处理完成后再调用公开裁剪方法。
  await nextTick()
  if (!active) return
  loaded.value = true
  preview()
}
function imageFailed() {
  loaded.value = false
  emit('failed', '图片无法读取，请重新选择 JPEG 或 PNG 图片')
}
function begin(event: MouseEvent) {
  if (event.button === 0 && loaded.value && !props.disabled) dragging = true
}
function move() { if (dragging) preview() }
function end() {
  if (dragging) preview()
  dragging = false
}
function zoom(method: 'zoomIn' | 'zoomOut' | 'resetZoom') {
  if (!loaded.value || props.disabled) return
  cropper.value?.[method]()
  preview()
}
function keydown(event: KeyboardEvent) {
  const method = ['+', '='].includes(event.key) ? 'zoomIn' : event.key === '-' ? 'zoomOut' : event.key === '0' ? 'resetZoom' : null
  if (!method) return
  event.preventDefault()
  zoom(method)
}
watch(() => props.disabled, (disabled) => { if (disabled) dragging = false })
onMounted(() => {
  cropper.value?.loadImage(props.file)
  // 库在 document 上处理鼠标拖动；适配器随后更新预览，框外松开也能收尾。
  document.addEventListener('mousemove', move)
  document.addEventListener('mouseup', end)
})
onScopeDispose(() => {
  active = false
  if (frame !== undefined) cancelAnimationFrame(frame)
  document.removeEventListener('mousemove', move)
  document.removeEventListener('mouseup', end)
})
</script>

<template>
  <div class="avatar-library-editor">
    <div class="avatar-library-stage" :class="{ 'avatar-library-stage--disabled': disabled }" tabindex="0"
      role="group" aria-label="头像取景" aria-describedby="avatar-library-help" :aria-disabled="disabled"
      @load.capture="imageLoaded" @error.capture="imageFailed" @mousedown="begin"
      @wheel.passive="preview" @touchmove.passive="preview" @touchend="preview" @keydown="keydown">
      <AvatarCropper ref="cropper" :output-size="512" :show-grid="true" :show-circle="false"
        background-color="rgba(0, 0, 0, 0)" @cropped="emit('cropped', $event)" />
    </div>
    <div class="avatar-library-tools" role="group" aria-label="头像缩放">
      <button type="button" :disabled="disabled || !loaded" @click="zoom('zoomOut')">缩小</button>
      <button type="button" :disabled="disabled || !loaded" @click="zoom('zoomIn')">放大</button>
      <button type="button" :disabled="disabled || !loaded" @click="zoom('resetZoom')">重置取景</button>
    </div>
    <p id="avatar-library-help" class="form-help">拖动照片调整位置，滚轮或按钮缩放；也可使用 +、−、0 键。</p>
  </div>
</template>
