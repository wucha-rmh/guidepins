<script setup lang="ts">
import { computed } from 'vue'
import FormField from './FormField.vue'
import { PIN_IMAGE_URL_LIMIT } from '../api/pinEditing'
import type { PinCoordinates } from '../types/pinEditing'

const props = defineProps<{
  existing: boolean
  /** 草稿坐标；拖动地图圆环时实时变化。 */
  coordinates: PinCoordinates
  busy: boolean
  error: string
}>()
const emit = defineEmits<{
  cancel: []
  save: []
  delete: []
}>()

// 外框重建时从页面保留的草稿恢复控件值。
const name = defineModel<string>('name', { required: true })
const description = defineModel<string>('description', { required: true })
const imageUrl = defineModel<string>('imageUrl', { required: true })
const confirmingDelete = defineModel<boolean>('confirmingDelete', { required: true })
const canSave = computed(() => name.value.trim().length > 0 && !props.busy)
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
      <FormField label="图片链接（可选）" control-id="pin-editing-image-url">
        <input id="pin-editing-image-url" v-model="imageUrl" type="url" inputmode="url"
          :maxlength="PIN_IMAGE_URL_LIMIT" :disabled="busy" placeholder="https://…" />
      </FormField>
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
