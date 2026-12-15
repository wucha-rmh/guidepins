<script setup lang="ts">
import { onMounted, onScopeDispose, ref, watch } from 'vue'
import 'maplibre-gl/dist/maplibre-gl.css'
import StatePanel from './StatePanel.vue'
import MapDisplayControl from './MapDisplayControl.vue'
import MapPinMenu from './MapPinMenu.vue'
import { useMetroDisplay } from '../composables/useMetroDisplay'
import { hasMetroLayers, metroLinesFor } from '../lib/basemap/metro'
import type { City } from '../types/city'
import type { MapPin } from '../types/publicMap'
import { createBasemap } from '../lib/basemap/createBasemap'
import type { DraftPoint } from '../lib/basemap/pinLayers'
import type { GuidePreviewPoint } from '../lib/basemap/guidePreviewLayer'
import type { GuideCoordinates } from '../features/guideImport/types'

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
  placingLabel?: string
  guidePreview: GuidePreviewPoint[]
  /** 打开具体地图后，菜单才展示图钉数量和有权限的操作。 */
  pinMenu?: { mapId: string; count: number; canAdd: boolean; canImport: boolean; busy: boolean }
}>()
const emit = defineEmits<{
  selectPin: [pinId: string]
  pick: [point: DraftPoint]
  moveDraft: [point: DraftPoint]
  addPin: []
  importGuide: []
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
    basemap.setGuidePreview(props.guidePreview)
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
watch(() => props.guidePreview, (points) => basemap?.setGuidePreview(points))
watch(() => props.placing, (placing) => basemap?.setPicking(placing))
watch(metroDisplay, (value) => basemap?.setMetroDisplay(value))

function focusCanvas() {
  container.value?.querySelector('canvas')?.focus({ preventScroll: true })
}

function fitView(view: 'urban' | 'city') {
  if (view === 'urban') basemap?.fitUrban()
  else basemap?.fitCity()
}
function focusGuidePoint(point: GuideCoordinates, panel?: DOMRect) {
  const bounds = container.value?.getBoundingClientRect()
  let offset: [number, number] = [0, 0]
  if (bounds && panel) {
    const left = Math.max(bounds.left, panel.left)
    const right = Math.min(bounds.right, panel.right)
    const top = Math.max(bounds.top, panel.top)
    const bottom = Math.min(bounds.bottom, panel.bottom)
    if (left < right && top < bottom) {
      // 浮窗可自由移动，将候选点放在未遮挡的最大矩形中央。
      const strips: { area: number; offset: [number, number] }[] = [
        { area: (left - bounds.left) * bounds.height, offset: [(left - bounds.right) / 2, 0] },
        { area: (bounds.right - right) * bounds.height, offset: [(right - bounds.left) / 2, 0] },
        { area: (top - bounds.top) * bounds.width, offset: [0, (top - bounds.bottom) / 2] },
        { area: (bounds.bottom - bottom) * bounds.width, offset: [0, (bottom - bounds.top) / 2] },
      ]
      const largest = strips.reduce((best, strip) => strip.area > best.area ? strip : best)
      if (largest.area > 0) offset = largest.offset
    }
  }
  basemap?.focusGuidePoint(point, offset)
}
defineExpose({ focusCanvas, focusGuidePoint })

onMounted(load)
watch(() => props.city, load)
onScopeDispose(() => basemap?.destroy())
</script>

<template>
  <section class="basemap-viewport" :aria-label="`${city.name}底图`" :aria-busy="state === 'loading'">
    <div ref="container" class="basemap-canvas"></div>
    <slot />
    <div v-if="state === 'ready'" class="map-view-actions" role="group" aria-label="地图工具">
      <MapPinMenu :key="pinMenu?.mapId" :count="pinMenu?.count" :can-add="pinMenu?.canAdd"
        :can-import="pinMenu?.canImport" :busy="pinMenu?.busy"
        @fit="fitView" @add="emit('addPin')" @import-guide="emit('importGuide')" />
    </div>
    <MapDisplayControl v-if="hasMetroLayers(city.code)" :model-value="metroDisplay" :disabled="state !== 'ready'"
      :lines="metroLinesFor(city.code)" @update:model-value="setMetroDisplay" />
    <div v-if="placing && state === 'ready'" class="map-placing-hint">
      <span role="status">{{ placingLabel ?? '点击地图放置新图钉' }}</span>
      <slot name="cancel-placement" />
    </div>
    <div v-if="state !== 'ready'" class="basemap-state">
      <StatePanel :kind="state" :title="state === 'loading' ? '正在加载底图' : '底图加载失败'"
        :description="state === 'loading' ? '正在读取地图，请稍候。' : error" retry-label="重试加载底图" @retry="load" />
    </div>
  </section>
</template>
