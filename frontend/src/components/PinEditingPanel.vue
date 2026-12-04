<script setup lang="ts">
import { computed, ref } from 'vue'
import FormField from './FormField.vue'
import type { PinCoordinates } from '../types/pinEditing'

const props = defineProps<{
  existing: boolean
  /** 草稿坐标；拖动地图圆环时实时变化。 */
  coordinates: PinCoordinates
  busy: boolean
  error: string
  imagePreview: string
  imageError: string
}>()
const emit = defineEmits<{
  cancel: []
  save: []
  delete: []
  chooseImage: [file: File]
  clearImage: []
}>()

// 外框重建时从页面保留的草稿恢复控件值。
const name = defineModel<string>('name', { required: true })
const description = defineModel<string>('description', { required: true })
const confirmingDelete = defineModel<boolean>('confirmingDelete', { required: true })
const canSave = computed(() => name.value.trim().length > 0 && !props.busy)
const picker = ref<HTMLInputElement | null>(null)
const failedImage = ref('')

function onImageSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // 草稿由编辑状态持有，清空控件后可以再次选同一个文件。
  input.value = ''
  if (file) emit('chooseImage', file)
}
</script>

<template>
  <form class="pin-editing-panel" aria-label="图钉编辑" @submit.prevent="emit('save')">
    <div class="pin-editing-fields stack-form">
      <FormField label="图钉名称" control-id="pin-editing-name">
        <input id="pin-editing-name" v-model="name" required maxlength="120" :disabled="busy"
          placeholder="例如：秦淮河畔的旧书店" />
      </FormField>
      <FormField label="说明（可选）" control-id="pin-editing-description">
        <textarea id="pin-editing-description" v-model="description" maxlength="2000" :disabled="busy" rows="4"
          placeholder="写下这个地点的看点、路线或提醒。"></textarea>
      </FormField>
      <div class="pin-image-field" role="group" aria-label="配图（可选）">
        <span class="pin-image-label">配图（可选）</span>
        <input id="pin-editing-image" ref="picker" type="file" accept="image/jpeg,image/png"
          aria-label="上传图片" :disabled="busy" hidden @change="onImageSelected" />
        <img v-if="imagePreview && failedImage !== imagePreview" :src="imagePreview" class="pin-image-preview"
          alt="配图预览" referrerpolicy="no-referrer" @error="failedImage = imagePreview" />
        <div class="pin-editing-actions">
          <button type="button" class="button button--secondary" :disabled="busy" @click="picker?.click()">
            {{ imagePreview ? '更换图片' : '上传图片' }}
          </button>
          <button v-if="imagePreview" type="button" class="button button--secondary"
            :disabled="busy" @click="emit('clearImage')">移除图片</button>
        </div>
        <p v-if="imageError" class="form-error" role="alert">{{ imageError }}</p>
        <p v-else-if="imagePreview && failedImage === imagePreview" class="form-help">图片无法预览，可重新选择。</p>
        <p v-else-if="!imagePreview" class="form-help">JPEG 或 PNG，最大 5 MB。</p>
      </div>
      <p class="pin-editing-coordinates">
        <span>经度 {{ coordinates.longitude.toFixed(6) }}</span>
        <span>纬度 {{ coordinates.latitude.toFixed(6) }}</span>
      </p>
      <p class="form-help">拖动地图上的虚线圆环可以调整位置。</p>
      <p v-if="busy" class="form-help" role="status">正在保存…</p>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    </div>
    <div class="pin-editing-footer">
      <div v-if="!confirmingDelete" class="pin-editing-actions">
        <button class="button button--primary" type="submit" :disabled="!canSave">保存图钉</button>
        <button class="button button--secondary" type="button" :disabled="busy" @click="emit('cancel')">取消</button>
        <button v-if="existing" class="button button--secondary pin-editing-delete"
          type="button" :disabled="busy" @click="confirmingDelete = true">删除图钉</button>
      </div>
      <div v-else class="pin-editing-confirm" role="group" aria-label="确认删除图钉">
        <p>删除后地图上不再显示这个地点，也无法恢复。</p>
        <div class="pin-editing-actions">
          <button class="button button--secondary pin-editing-delete" type="button" :disabled="busy"
            @click="emit('delete')">确认删除</button>
          <button class="button button--secondary" type="button" :disabled="busy" @click="confirmingDelete = false">
            保留图钉
          </button>
        </div>
      </div>
    </div>
  </form>
</template>
