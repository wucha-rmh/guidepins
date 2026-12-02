<script setup lang="ts">
import { onMounted, onScopeDispose, ref, watch } from 'vue'
import 'maplibre-gl/dist/maplibre-gl.css'
import StatePanel from './StatePanel.vue'
import MapDisplayControl from './MapDisplayControl.vue'
import { useMetroDisplay } from '../composables/useMetroDisplay'
import { hasMetroLayers, metroLinesFor } from '../lib/basemap/metro'
import type { City } from '../types/city'
import type { MapPin } from '../types/publicMap'
import { createBasemap } from '../lib/basemap/createBasemap'
import type { DraftPoint } from '../lib/basemap/pinLayers'

const props = defineProps<{
  city: City
  /** 当前公共地图的图钉；为空时只显示地市底图。 */
  pins: MapPin[]
  /** 选中的图钉，与当前地点卡片共用同一份状态。 */
  selectedPinId: string
  /** 编辑中的草稿位置；为空时只显示选中图钉。 */
  draftPin: DraftPoint | null
  /** 放置新图钉模式：点空白处取点，光标改为十字。 */
  placing: boolean
}>()
const emit = defineEmits<{
  selectPin: [pinId: string]
  pick: [point: DraftPoint]
  moveDraft: [point: DraftPoint]
}>()

const container = ref<HTMLElement | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
const error = ref('')
const { metroDisplay, setMetroDisplay } = useMetroDisplay(() => props.city.code)
let basemap: ReturnType<typeof createBasemap> | undefined

function load() {
  if (!container.value) return
  basemap?.destroy()
  basemap = undefined
  state.value = 'loading'
  error.value = ''
  try {
    basemap = createBasemap(container.value, props.city, {
      ready: () => { state.value = 'ready' },
      failed: (message) => { error.value = message; state.value = 'error' },
      pinSelected: (pinId) => emit('selectPin', pinId),
      mapPicked: (point) => emit('pick', point),
      draftMoved: (point) => emit('moveDraft', point),
    })
    basemap.setMetroDisplay(metroDisplay.value)
    // 重试加载后立即恢复已有图钉，避免底图与侧栏短暂不一致。
    basemap.setPins(props.pins, props.selectedPinId)
    basemap.fitPins(props.pins)
    basemap.setDraftPin(props.draftPin)
    basemap.setPicking(props.placing)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '底图初始化失败，请重试。'
    state.value = 'error'
  }
}

// 打开或切换公共地图时把视野收到图钉范围；清除图钉（关闭地图）时保持当前视野。
watch(() => props.pins, (pins) => {
  basemap?.setPins(pins, props.selectedPinId)
  basemap?.fitPins(pins)
})
watch(() => props.selectedPinId, (selectedPinId) => basemap?.setPins(props.pins, selectedPinId))
watch(() => props.draftPin, (draftPin) => basemap?.setDraftPin(draftPin))
watch(() => props.placing, (placing) => basemap?.setPicking(placing))
watch(metroDisplay, (value) => basemap?.setMetroDisplay(value))

function flyToPin(pinId: string) {
  basemap?.flyToPin(pinId)
}
function focusCanvas() {
  container.value?.querySelector('canvas')?.focus({ preventScroll: true })
}
defineExpose({ flyToPin, focusCanvas })

onMounted(load)
watch(() => props.city, load)
onScopeDispose(() => basemap?.destroy())
</script>

<template>
  <section class="basemap-viewport" :aria-label="`${city.name}底图`" :aria-busy="state === 'loading'">
    <div ref="container" class="basemap-canvas"></div>
    <slot />
    <div class="map-caption">
      <strong>{{ city.name }}</strong>
      <span v-if="pins.length" class="map-pin-count">{{ pins.length }} 处地点</span>
    </div>
    <div class="map-view-actions" role="group" aria-label="地图视野">
      <button class="button button--secondary" type="button" :disabled="state !== 'ready'"
        @click="basemap?.fitUrban()">主城区</button>
      <button class="button button--secondary" type="button" :disabled="state !== 'ready'"
        @click="basemap?.fitCity()">查看全市</button>
    </div>
    <MapDisplayControl v-if="hasMetroLayers(city.code)" :model-value="metroDisplay" :disabled="state !== 'ready'"
      :lines="metroLinesFor(city.code)" @update:model-value="setMetroDisplay" />
    <p v-if="placing && state === 'ready'" class="map-placing-hint" role="status">
      点击地图放置新图钉 · 按 Esc 取消
    </p>
    <div v-if="state !== 'ready'" class="basemap-state">
      <StatePanel :kind="state" :title="state === 'loading' ? '正在加载底图' : '底图加载失败'"
        :description="state === 'loading' ? '正在读取地图，请稍候。' : error" retry-label="重试加载底图" @retry="load" />
    </div>
  </section>
</template>
