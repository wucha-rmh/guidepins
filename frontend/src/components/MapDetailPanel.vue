<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import GuideContent from './GuideContent.vue'
import type { MapPin } from '../types/publicMap'
import type { GuideDetail } from '../types/guideEditing'
import type { GuidesState } from '../composables/useGuides'

// 只呈现当前点选的地点；披露层级、选中状态及业务操作由地图页面协调。
const props = defineProps<{
  pin: MapPin
  number: number
  expanded: boolean
  guideId: string
  guides: GuideDetail[]
  guideState: GuidesState
  guideError: string
  pins: MapPin[]
  editable: boolean
}>()
defineEmits<{
  close: []; expand: []; collapse: []; editPin: []; openGuide: [guideId: string]
  back: []; retryGuides: []; focusPin: [pinId: string]
}>()
const guide = computed(() => props.guides.find(item => item.id === props.guideId))
const card = ref<HTMLElement | null>(null)
onMounted(() => card.value?.focus({ preventScroll: true }))
// 层级切换后把焦点留在当前内容里；返回详情时回到关联攻略入口。
watch(() => props.guideId, async (id) => {
  await nextTick()
  card.value?.querySelector<HTMLButtonElement>(id ? '.place-back' : '.place-source')?.focus({ preventScroll: true })
})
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
      <template v-if="guideId">
        <button type="button" class="text-link place-back" @click="$emit('back')">← 返回地点详情</button>
        <p v-if="guideState === 'loading'" class="muted" role="status">正在加载攻略…</p>
        <div v-else-if="guideState === 'error'" class="place-feedback" role="alert">
          <p>{{ guideError }}</p><button type="button" class="text-link" @click="$emit('retryGuides')">重新加载</button>
        </div>
        <template v-else-if="guide">
          <h3 class="place-guide-title">{{ guide.title }}</h3>
          <GuideContent :guide="guide" :pins="pins" @focus-pin="$emit('focusPin', $event)" />
        </template>
        <p v-else class="muted">这篇攻略已不可用，请返回查看其他出处</p>
      </template>
      <template v-else-if="expanded">
        <p v-if="pin.description" class="place-description">{{ pin.description }}</p>
        <p v-else class="muted">这个地点暂时没有说明</p>
        <div class="place-sources">
          <h3>攻略与出处<span>{{ pin.guides.length }} 篇</span></h3>
          <div v-if="pin.guides.length" class="place-source-list">
            <button v-for="source in pin.guides" :key="source.id" type="button" class="place-source"
              @click="$emit('openGuide', source.id)"><span>{{ source.title }}</span><span aria-hidden="true">→</span></button>
          </div>
          <p v-else class="muted">暂未关联攻略</p>
        </div>
      </template>
      <p v-else-if="summary" class="place-summary">{{ summary }}</p>
      <p v-else class="muted">展开查看详情与关联攻略</p>
    </div>
    <footer v-if="!guideId" class="place-card-actions">
      <button type="button" class="button" :class="expanded ? 'button--secondary' : 'button--primary'"
        :aria-expanded="expanded" @click="expanded ? $emit('collapse') : $emit('expand')">{{ expanded ? '收起详情' : '展开详情' }}</button>
      <button v-if="expanded && editable" type="button" class="text-link" @click="$emit('editPin')">编辑地点</button>
    </footer>
  </section>
</template>
