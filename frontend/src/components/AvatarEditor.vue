<script setup lang="ts">
import { ref } from 'vue'
import { useAuth } from '../composables/useAuth'
import { useAvatar } from '../composables/useAvatar'
import AccountAvatar from './AccountAvatar.vue'
import './AvatarEditor.css'

// 个人页面只组合账号功能，选图、预览和保存反馈由头像组件独立维护。
const { user } = useAuth()
const { preview, preparing, busy, error, notice, choose, save, reset } = useAvatar()
const picker = ref<HTMLInputElement | null>(null)
function selected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) void choose(file)
}
</script>

<template>
  <div class="avatar-editor" :aria-busy="busy || preparing">
    <div class="avatar-editor-head">
      <div class="avatar-preview"><img v-if="preview" :src="preview" alt="新头像预览" /><AccountAvatar v-else :account="user" /></div>
      <div class="avatar-editor-copy">
        <button type="button" class="text-link" :disabled="busy || preparing" @click="picker?.click()">{{ preview ? '重新选择' : '更换头像' }}</button>
        <p>JPEG / PNG，最大 5MB</p>
      </div>
      <input ref="picker" class="visually-hidden" type="file" accept="image/jpeg,image/png" aria-label="选择头像文件" tabindex="-1" @change="selected" />
    </div>
    <p v-if="preparing" class="form-help" role="status">正在准备预览…</p>
    <template v-if="preview">
      <p class="form-help">将保存为预览中的圆形头像</p>
      <div class="avatar-editor-actions">
        <button type="button" class="button button--primary" :disabled="busy" @click="save">{{ busy ? '正在保存…' : '保存头像' }}</button>
        <button type="button" class="button button--secondary" :disabled="busy" @click="reset">取消</button>
      </div>
    </template>
    <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="form-success" role="status">{{ notice }}</p>
  </div>
</template>
