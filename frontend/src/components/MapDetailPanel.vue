<script setup lang="ts">
import { ref } from 'vue'
import type { MapPin } from '../types/publicMap'

// 卡片只负责当前地点的展示，切换地点时由地图页面重新创建。
defineProps<{
  pin: MapPin
  editable: boolean
}>()
defineEmits<{ editPin: [] }>()
const failedImage = ref('')
</script>

<template>
  <div class="place-card-body">
    <img v-if="pin.imageUrl && /^https:\/\//i.test(pin.imageUrl) && failedImage !== pin.imageUrl"
      :key="pin.imageUrl" :src="pin.imageUrl" :alt="pin.name + '的图片'" class="place-image"
      decoding="async" referrerpolicy="no-referrer" @error="failedImage = pin.imageUrl" />
    <p v-if="pin.description" class="place-description">{{ pin.description }}</p>
  </div>
  <footer v-if="editable" class="place-card-actions">
    <button type="button" class="text-link" @click="$emit('editPin')">编辑地点</button>
  </footer>
</template>
