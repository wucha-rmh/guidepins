<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { MapPin } from '../types/publicMap'

// 只呈现当前点选的地点；披露层级、选中状态及业务操作由地图页面协调。
const props = defineProps<{
  pin: MapPin
  number: number
  expanded: boolean
  editable: boolean
}>()
defineEmits<{
  close: []; expand: []; collapse: []; editPin: []
}>()
const card = ref<HTMLElement | null>(null)
onMounted(() => card.value?.focus({ preventScroll: true }))
const summary = computed(() => {
  const text = props.pin.description?.trim().replace(/\s+/g, ' ') ?? ''
  return text.length > 72 ? `${text.slice(0, 72)}…` : text
})
</script>

<template>
  <section ref="card" class="place-card" tabindex="-1" aria-labelledby="place-heading" @keydown.esc.stop="$emit('close')">
    <header class="place-card-heading">
      <span class="place-number" aria-hidden="true">{{ number }}</span>
      <div><p class="place-context">当前地点</p><h2 id="place-heading">{{ pin.name }}</h2></div>
      <button type="button" class="icon-button" aria-label="关闭地点详情" @click="$emit('close')">
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
      </button>
    </header>
    <div class="place-card-body">
      <template v-if="expanded">
        <p v-if="pin.description" class="place-description">{{ pin.description }}</p>
        <p v-else class="muted">这个地点暂时没有说明</p>
      </template>
      <p v-else-if="summary" class="place-summary">{{ summary }}</p>
      <p v-else class="muted">这个地点暂时没有说明</p>
    </div>
    <footer class="place-card-actions">
      <button type="button" class="button" :class="expanded ? 'button--secondary' : 'button--primary'"
        :aria-expanded="expanded" @click="expanded ? $emit('collapse') : $emit('expand')">{{ expanded ? '收起详情' : '展开详情' }}</button>
      <button v-if="expanded && editable" type="button" class="text-link" @click="$emit('editPin')">编辑地点</button>
    </footer>
  </section>
</template>
