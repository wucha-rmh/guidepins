<script setup lang="ts">
import { computed, ref } from 'vue'
import { pinImageSource } from '../api/publicMap'
import type { MapPin } from '../types/publicMap'

// 卡片只负责当前地点的展示，切换地点时由地图页面重新创建。
const props = defineProps<{
  pin: MapPin
  editable: boolean
}>()
defineEmits<{ editPin: [] }>()
const failedImage = ref('')
const imageSrc = computed(() => pinImageSource(props.pin.imageUrl))
</script>

<template>
  <div class="place-card-body">
    <img v-if="imageSrc && failedImage !== imageSrc"
      :key="imageSrc" :src="imageSrc" :alt="pin.name + '的图片'" class="place-image"
      decoding="async" referrerpolicy="no-referrer" @error="failedImage = imageSrc" />
    <p v-if="pin.description" class="place-description">{{ pin.description }}</p>
  </div>
  <footer v-if="editable" class="place-card-actions">
    <button type="button" class="text-link" @click="$emit('editPin')">编辑地点</button>
  </footer>
</template>
