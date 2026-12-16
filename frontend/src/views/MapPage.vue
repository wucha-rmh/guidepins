<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuth } from '../composables/useAuth'
import MyMapsPanel from '../components/MyMapsPanel.vue'
import MapSettingsPanel from '../components/MapSettingsPanel.vue'
import { useOwnedMaps } from '../composables/useOwnedMaps'
import type { ManagedMap } from '../types/mapManagement'
import '../styles/components/MapManagement.css'
import PinEditingPanel from '../components/PinEditingPanel.vue'
import { normalizeCoordinates } from '../api/pinEditing'
import { usePinEditing } from '../composables/usePinEditing'
import '../styles/components/PinEditingPanel.css'
import '../styles/components/MapDetailPanel.css'
import BasemapViewport from '../components/BasemapViewport.vue'
import { useCities } from '../composables/useCities'
import FloatingPinCard from '../components/FloatingPinCard.vue'
import MapPinWindowLayer from '../components/MapPinWindowLayer.vue'
import PublicMapPanel from '../components/PublicMapPanel.vue'
import type { MapPin } from '../types/publicMap'
import { usePublicMapDetail } from '../composables/usePublicMapDetail'
import { usePublicMaps } from '../composables/usePublicMaps'
import StatePanel from '../components/StatePanel.vue'
import OfflineDownloadPanel from '../components/OfflineDownloadPanel.vue'
import GuideImportPanel from '../features/guideImport/GuideImportPanel.vue'
import { useGuideImport } from '../features/guideImport/useGuideImport'
import { isActiveGuideImport, type GuideCandidate, type GuideCoordinates, type GuideImportConfirmationInput,
  type GuidePinDraft } from '../features/guideImport/types'
import type { GuidePreviewPoint } from '../lib/basemap/guidePreviewLayer'
import { mapPreferences } from '../features/settings/mapPreferences'

const route = useRoute()
const router = useRouter()
const auth = useAuth()
const { user, state: authState, error: authError, restore } = auth
const { cities, state: cityState, error: cityError, reload: reloadCities } = useCities()
const cityId = computed(() => String(route.params.cityId ?? ''))
const mapId = computed(() => (route.params.mapId ? String(route.params.mapId) : ''))
const mine = computed(() => route.query.tab === 'mine')
const loginRoute = computed(() => ({ name: 'auth', query: { redirect: route.fullPath } }))
const owned = useOwnedMaps(() => cities.value.some((item) => item.id === cityId.value) ? cityId.value : '')
const ownedMap = computed(() => owned.maps.value.find((map) => map.id === mapId.value && map.ownerId === user.value?.id))

// 列表与详情各自读取接口，URL 是地图选择的唯一来源：刷新或直接粘贴地址都能恢复。
const { maps, state: mapsState, error: mapsError, reload: reloadMaps } = usePublicMaps(() => cityId.value)
const { detail, state: detailState, error: detailError, notFound: detailNotFound, reload: reloadDetail } =
  usePublicMapDetail(() => authState.value === 'ready' ? mapId.value : '', () => user.value?.id ?? '')
const adminCanRename = computed(() => authState.value === 'ready' && user.value?.role === 'admin' &&
  mapsState.value === 'ready' && maps.value.some((map) => map.id === mapId.value))
// 本人的地图，或管理员可维护的公开地图；与后端「所有者 或 管理员且公开」一致。
const canEditPins = computed(() => !!ownedMap.value || adminCanRename.value)

const city = computed(() => cities.value.find((item) => item.id === cityId.value))
const emptyPins: MapPin[] = []
const pins = computed(() => !mapMissing.value && detail.value?.cityId === cityId.value ? detail.value.pins : emptyPins)
const mapName = computed(() => detail.value?.name ?? '')

// 地址里的地图不存在，或详情不属于当前地市时，按“找不到”处理，避免串到别的城市。
const mapMissing = computed(() => mapId.value !== '' &&
  (detailNotFound.value || (detail.value !== null && detail.value.cityId !== cityId.value)))

const NEW_PIN_WINDOW = 'new-pin-draft'
const GUIDE_WINDOW = 'guide-import'
type PinWindow = { id: string; order: number; minimized: boolean; offset: number }
// 每个地点保有自己的窗口。选中着色和快捷键跟随最前面的窗口。
const pinWindows = ref<PinWindow[]>([])
let nextWindowOrder = 0
const windowsByOrder = computed(() => [...pinWindows.value].sort((a, b) => b.order - a.order))
const topPinWindow = computed(() => windowsByOrder.value.find(entry => !entry.minimized))
const pinById = computed(() => new Map(pins.value.map((pin, index) => [pin.id, { pin, number: index + 1 }])))
const viewport = ref<InstanceType<typeof BasemapViewport> | null>(null)
const windowLayer = ref<InstanceType<typeof MapPinWindowLayer> | null>(null)
const canImportGuide = computed(() => authState.value === 'ready' && !!user.value &&
  (mapId.value ? canEditPins.value && detail.value?.id === mapId.value && !mapMissing.value : !!city.value))
const guideImport = useGuideImport(() => ({
  mapId: mapId.value || null, cityId: cityId.value, cityName: city.value?.name ?? '',
  name: mapId.value ? mapName.value : `${city.value?.name ?? ''} · 攻略创建地图`,
}),
  () => canImportGuide.value)
const guideEntry = guideImport.entry
const guideTitle = computed(() => {
  if (!mapId.value) return '从攻略创建地图'
  if (guideEntry.value?.saved) return '攻略导入'
  return guideImport.task.value?.status === 'completed' ? '攻略预览' : '攻略分析'
})
const guideWindowOrder = ref(0)
const guideDraftMinimized = ref(false)
// 浮窗在区域变化时可能重建，当前地图的表单草稿由页面持有。
const guideDraft = reactive({ url: '', text: '', showText: false, editing: false })
const activeWindowId = computed(() => guideImport.open.value && guideWindowOrder.value > (topPinWindow.value?.order ?? 0)
  ? GUIDE_WINDOW : topPinWindow.value?.id ?? '')
const selectedPinId = computed(() => pinById.value.has(activeWindowId.value) ? activeWindowId.value : '')
const focusedGuidePlace = ref('')
const guidePickingPlace = ref('')
watch(() => guideImport.task.value?.importId, () => {
  focusedGuidePlace.value = ''
  guidePickingPlace.value = ''
}, { flush: 'sync' })
const guidePreviewPoints = computed<GuidePreviewPoint[]>(() => {
  const entry = guideEntry.value
  if (!guideImport.open.value || guideDraft.editing || entry?.task?.status !== 'completed' || entry.saved) return []
  return entry.drafts.flatMap(draft => {
    const ref = draft.place.name
    return draft.location ? [{ ...draft.location.coordinates, ref, focused: ref === focusedGuidePlace.value }] : []
  })
})

function chooseGuideCandidate(draft: GuidePinDraft, candidate: GuideCandidate, panel?: DOMRect) {
  if (!guideImport.open.value || guideEntry.value?.confirming || !candidate.coordinates) return
  guidePickingPlace.value = ''
  draft.location = { candidateRef: candidate.ref, coordinates: candidate.coordinates }
  draft.selected = true
  focusedGuidePlace.value = draft.place.name
  viewport.value?.focusGuidePoint(candidate.coordinates, panel)
}

function startGuidePicking(draft: GuidePinDraft) {
  if (!guideImport.open.value || guideEntry.value?.confirming || pinEditing.phase.value !== 'idle') return
  if (guidePickingPlace.value === draft.place.name) {
    cancelGuidePicking()
    return
  }
  guidePickingPlace.value = draft.place.name
  viewport.value?.focusCanvas()
}

function cancelGuidePicking() {
  guidePickingPlace.value = ''
  void focusActiveWindow()
}

function pickMapPoint(point: GuideCoordinates) {
  if (!guidePickingPlace.value) {
    pinEditing.placeAt(point)
    return
  }
  const draft = guideEntry.value?.drafts.find(item => item.place.name === guidePickingPlace.value)
  if (guideImport.open.value && draft) {
    draft.location = { coordinates: normalizeCoordinates(point) }
    draft.selected = true
    focusedGuidePlace.value = draft.place.name
  }
  cancelGuidePicking()
}

async function saveGuidePins(input: GuideImportConfirmationInput) {
  const targetMapId = mapId.value
  const targetCityId = cityId.value
  const targetUserId = user.value?.id
  const saved = await guideImport.confirm(input)
  if (!saved || mapId.value !== targetMapId || cityId.value !== targetCityId || user.value?.id !== targetUserId) return
  if (saved.map) {
    await createdMap(saved.map)
    return
  }
  if (detail.value?.id === targetMapId) {
    // 保存响应已确认提交，先应用新图钉，再重新读取地图的完整数据。
    const merged = new Map(detail.value.pins.map(pin => [pin.id, pin]))
    for (const pin of saved.pins) merged.set(pin.id, pin)
    detail.value = { ...detail.value, pins: [...merged.values()] }
  }
  void reloadDetail({ keepData: true })
  void owned.refresh()
}

function raiseGuideWindow() {
  if (!guideWindowOrder.value || activeWindowId.value !== GUIDE_WINDOW) guideWindowOrder.value = ++nextWindowOrder
}

function hideGuideWindow() {
  // 已提交的任务沿用全局任务条，未提交的表单收进地图浮窗列表。
  guideDraftMinimized.value = !guideEntry.value
  guideImport.close()
}

async function minimizeGuideWindow() {
  hideGuideWindow()
  await nextTick()
  if (guideDraftMinimized.value) windowLayer.value?.focusMinimized(GUIDE_WINDOW)
  else void focusActiveWindow()
}

function closeGuideImport() {
  guideDraftMinimized.value = false
  guideWindowOrder.value = 0
  guideImport.close()
  void focusActiveWindow()
}

watch([mapId, cityId, () => user.value?.id], () => {
  pinWindows.value = []
  guideWindowOrder.value = 0
  guideDraftMinimized.value = false
  Object.assign(guideDraft, { url: '', text: '', showText: false, editing: false })
}, { flush: 'sync' })
watch([pinById, detailState], ([currentPins, state]) => {
  if (state === 'ready') pinWindows.value = pinWindows.value.filter(entry => entry.id === NEW_PIN_WINDOW || currentPins.has(entry.id))
  else if (state === 'error') pinWindows.value = []
})

// 编辑和详情共用浮窗，地图点选只在放置模式下写入草稿坐标。
const pinEditing = usePinEditing({
  mapId: () => mapId.value,
  onSaved: async (pin, kind) => {
    // 同一张地图写入后刷新数据，原有浮窗和收起列表继续使用各自的状态。
    const savedMapId = mapId.value
    await reloadDetail({ keepData: true })
    if (kind === 'create' && detail.value?.id === savedMapId && !pinWindows.value.some(entry => entry.id === pin.id)) selectPin(pin.id)
    void owned.refresh()
  },
  onDeleted: (pinId) => {
    closePlace(pinId)
    void reloadDetail({ keepData: true })
    void owned.refresh()
  },
})
const editorTitle = computed(() => {
  if (!canEditPins.value || !detail.value || mapMissing.value || pinEditing.phase.value !== 'editing') return
  return pinEditing.target.value?.kind === 'edit' ? '编辑图钉' : '新增图钉'
})
const pinMenu = computed(() => detail.value && !mapMissing.value ? {
  mapId: detail.value.id,
  count: pins.value.length,
  canAdd: canEditPins.value && pinEditing.phase.value === 'idle' && !guideImport.open.value,
  canImport: canImportGuide.value && pinEditing.phase.value === 'idle' && !guideImport.open.value,
  busy: pinEditing.busy.value,
} : undefined)
const editingWindowId = computed(() => {
  if (!editorTitle.value) return ''
  const target = pinEditing.target.value
  return target?.kind === 'edit' ? target.pinId : NEW_PIN_WINDOW
})
watch(editingWindowId, (id, previous) => {
  if (previous === NEW_PIN_WINDOW) pinWindows.value = pinWindows.value.filter(entry => entry.id !== previous)
  if (id) raiseWindow(id)
})
const minimizedWindows = computed(() => {
  const windows = windowsByOrder.value.flatMap(entry => {
    if (!entry.minimized) return []
    const title = pinById.value.get(entry.id)?.pin.name ?? (entry.id === NEW_PIN_WINDOW ? editorTitle.value : '')
    return title ? [{ id: entry.id, title }] : []
  })
  if (guideDraftMinimized.value && canImportGuide.value) windows.unshift({ id: GUIDE_WINDOW, title: guideTitle.value })
  return windows
})

watch(pinEditing.notice, (notice, _previous, onCleanup) => {
  if (!notice) return
  const timeout = window.setTimeout(() => { pinEditing.notice.value = '' }, 3000)
  onCleanup(() => window.clearTimeout(timeout))
})

function editPin(pinId: string) {
  const pin = pinById.value.get(pinId)?.pin
  if (canEditPins.value && pinEditing.phase.value === 'idle' && pin) pinEditing.startEditing(pin)
}

function startPinPlacement() {
  if (!canEditPins.value || !detail.value || mapMissing.value) return
  pinEditing.startPlacing()
  if (narrowLayout.matches) void setSidebarCollapsed(true)
  viewport.value?.focusCanvas()
}

async function cancelPinEditing() {
  if (pinEditing.busy.value) return
  pinEditing.cancel()
  await focusActiveWindow()
}

// 丢失可见性或写权限时立即移除表单，忽略旧写请求的返回结果。
watch(canEditPins, (allowed) => { if (!allowed) pinEditing.discard() })
watch(mapMissing, (missing) => { if (missing) pinEditing.discard() })
watch(pinEditing.phase, (phase) => {
  if (phase !== 'idle' && guideImport.open.value) hideGuideWindow()
}, { flush: 'sync' })

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  if (guidePickingPlace.value) cancelGuidePicking()
  else if (pinEditing.phase.value === 'placing') cancelPinEditing()
  else if (activeWindowId.value) closeWindow(activeWindowId.value)
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

const narrowLayout = window.matchMedia('(max-width: 720px)')
function initialSidebarCollapsed(automatic: boolean) {
  const { sidebarMode } = mapPreferences.value
  return sidebarMode === 'auto' ? automatic : sidebarMode === 'collapsed'
}
const sidebarCollapsed = ref(initialSidebarCollapsed(narrowLayout.matches))
const sidebar = ref<HTMLElement | null>(null)
const sidebarToggle = ref<HTMLButtonElement | null>(null)
let sidebarScrollTop = 0

async function setSidebarCollapsed(collapsed: boolean) {
  if (sidebarCollapsed.value === collapsed) return
  if (collapsed) {
    sidebarScrollTop = sidebar.value?.scrollTop ?? 0
    if (sidebar.value?.contains(document.activeElement)) sidebarToggle.value?.focus()
  }
  // 仅隐藏侧栏，不卸载表单和详情；地图已有 ResizeObserver 负责扩展画布。
  sidebarCollapsed.value = collapsed
  if (!collapsed) {
    await nextTick()
    if (sidebar.value) sidebar.value.scrollTop = sidebarScrollTop
  }
}
watch([cityId, mapId], ([city], [previousCity]) => {
  // 复用同一个地图页面时也读取固定偏好，自动模式沿用切城时展开列表的行为。
  if (city !== previousCity || mapPreferences.value.sidebarMode !== 'auto') {
    void setSidebarCollapsed(initialSidebarCollapsed(false))
  }
  if (city !== previousCity) sidebarScrollTop = 0
})
watch(mine, (value) => { if (value) void setSidebarCollapsed(false) })
watch(guideImport.open, (open) => {
  if (!open) {
    guidePickingPlace.value = ''
    return
  }
  guideDraftMinimized.value = false
  raiseGuideWindow()
  if (narrowLayout.matches) void setSidebarCollapsed(true)
  void focusActiveWindow()
}, { immediate: true, flush: 'sync' })

function selectTab(tab: 'public' | 'mine') {
  void router.replace({ path: route.path, query: tab === 'mine' ? { tab: 'mine' } : {} })
}

/** 侧栏城市下拉：换城市回到该市的地市底图，保留「我的地图」分类。 */
function switchCity(event: Event) {
  const next = (event.target as HTMLSelectElement).value
  if (!next || next === cityId.value) return
  void router.push({ name: 'city-map', params: { cityId: next }, query: mine.value ? { tab: 'mine' } : {} })
}

async function createdMap(map: ManagedMap) {
  owned.applyMap(map)
  await router.push({ name: 'public-map', params: { cityId: map.cityId, mapId: map.id }, query: { tab: 'mine' } })
}

function updatedMap(map: ManagedMap) {
  // 写入返回后合并个人记录并刷新公共列表，使名称、公开状态与更新时间保持一致。
  if (detail.value?.id === map.id) detail.value = { ...detail.value, name: map.name }
  owned.applyMap(map)
  void reloadMaps()
}

function raiseWindow(id: string) {
  if (guideImport.open.value && narrowLayout.matches) hideGuideWindow()
  const entry = pinWindows.value.find(item => item.id === id)
  if (!entry) {
    pinWindows.value.push({ id, order: ++nextWindowOrder, minimized: false, offset: (pinWindows.value.length % 5) * 24 })
  } else if (activeWindowId.value !== id || entry.minimized) {
    entry.minimized = false
    entry.order = ++nextWindowOrder
  }
}

async function selectPin(pinId: string) {
  if (guidePickingPlace.value || pinEditing.phase.value === 'placing' || !pinById.value.has(pinId)) return
  if (narrowLayout.matches) void setSidebarCollapsed(true)
  await restoreWindow(pinId)
}

async function restoreWindow(id: string) {
  if (id === GUIDE_WINDOW) {
    if (pinEditing.phase.value === 'idle') guideImport.show()
    return
  }
  raiseWindow(id)
  await nextTick()
  windowLayer.value?.focusWindow(id)
}

async function minimizeWindow(entry: PinWindow) {
  entry.minimized = true
  entry.order = ++nextWindowOrder
  await nextTick()
  windowLayer.value?.focusMinimized(entry.id)
}

function closeWindow(id: string) {
  if (id === GUIDE_WINDOW) closeGuideImport()
  else if (editingWindowId.value === id) cancelPinEditing()
  else closePlace(id)
}

function closePlace(id: string) {
  pinWindows.value = pinWindows.value.filter(entry => entry.id !== id)
  void focusActiveWindow()
}

async function focusActiveWindow() {
  await nextTick()
  if (activeWindowId.value) windowLayer.value?.focusWindow(activeWindowId.value)
  else viewport.value?.focusCanvas()
}

</script>

<template>
  <div v-if="cityState !== 'ready'" class="not-found-page">
    <StatePanel :kind="cityState === 'error' ? 'error' : 'loading'"
      :title="cityState === 'error' ? '地市信息加载失败' : '正在加载地市'"
      :description="cityState === 'error' ? cityError : '正在恢复当前地市，请稍候。'" @retry="reloadCities">
      <RouterLink class="text-link" to="/">返回地市选择</RouterLink>
    </StatePanel>
  </div>
  <div v-else-if="!city" class="not-found-page">
    <StatePanel kind="empty" title="找不到这个地市" description="地市可能已下线，请从目录重新选择。">
      <RouterLink class="button button--primary" to="/">返回地市选择</RouterLink>
    </StatePanel>
  </div>
  <div v-else class="map-page">
    <header class="map-page-heading">
      <div class="map-heading-title"><RouterLink class="back-link" to="/"><span aria-hidden="true">←</span>城市目录</RouterLink><span class="heading-divider" aria-hidden="true"></span>
        <h1>{{ city.name }}</h1>
        <span v-if="mapId" class="current-map-name" :title="mapName">{{ mapMissing ? '地图不可访问' : mapName || (detailState === 'error' ? '地图详情不可用' : '正在加载地图…') }}</span></div>
      <RouterLink v-if="mapId" class="button button--secondary close-map" :to="{ name: 'city-map', params: { cityId }, query: mine ? { tab: 'mine' } : {} }"><span aria-hidden="true">×</span>关闭地图</RouterLink>
    </header>
    <div class="map-workspace" :class="{ 'map-workspace--sidebar-collapsed': sidebarCollapsed }">
      <aside v-show="!sidebarCollapsed" id="map-sidebar" ref="sidebar" class="map-sidebar" aria-label="地图列表与操作">
        <label v-if="cities.length > 1" class="map-city-switch">
          <span class="map-city-switch-label">城市</span>
          <select :value="cityId" aria-label="切换城市" @change="switchCity">
            <option v-for="item in cities" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <div class="map-tabs" role="group" aria-label="地图列表分类">
          <button type="button" :aria-pressed="!mine" @click="selectTab('public')">公共地图</button>
          <button type="button" :aria-pressed="mine" @click="selectTab('mine')">我的地图</button>
        </div>
        <PublicMapPanel v-if="!mine" :city-id="cityId" :maps="maps" :state="mapsState" :error="mapsError"
          :selected-map-id="mapId" @retry="reloadMaps" />
        <StatePanel v-else-if="authState === 'loading'" kind="loading" title="正在恢复登录" description="请稍候。" />
        <StatePanel v-else-if="authState === 'error'" kind="error" title="无法确认登录状态" :description="authError" @retry="restore" />
        <StatePanel v-else-if="!user" kind="empty" title="登录后查看自己的地图" description="在这座城市留下一份自己的手记。">
          <RouterLink class="button button--primary" :to="loginRoute">去登录</RouterLink>
        </StatePanel>
        <MyMapsPanel v-else :key="`${cityId}:${user.id}`" :city-id="cityId" :maps="owned.maps.value" :state="owned.state.value" :error="owned.error.value"
          :selected-map-id="mapId" @retry="owned.reload" @created="createdMap" @create-from-guide="guideImport.show" />
        <StatePanel v-if="mapId && authState === 'loading'" kind="loading" title="正在确认地图访问权限" description="登录状态恢复后自动读取地图。" />
        <StatePanel v-else-if="mapId && authState === 'error'" kind="error" title="无法确认地图访问权限" :description="authError" @retry="restore" />
        <StatePanel v-else-if="mapMissing" kind="empty" title="找不到这张地图" description="地图可能不存在、不可访问，或不属于当前城市。">
          <RouterLink v-if="!user" class="text-link" :to="loginRoute">如果这是你的私人地图，请先登录</RouterLink>
          <RouterLink class="text-link" :to="{ name: 'city-map', params: { cityId }, query: mine ? { tab: 'mine' } : {} }">返回城市底图</RouterLink>
        </StatePanel>
        <MapSettingsPanel v-else-if="detail && (ownedMap || adminCanRename)" :key="`${detail.id}:${user?.id}`" :map="detail" :owned="ownedMap"
          :admin-can-rename="adminCanRename" @updated="updatedMap" />
        <StatePanel v-if="mapId && !mapMissing && detailState === 'loading'" kind="loading" title="正在加载地图详情" description="读取地点信息，请稍候" />
        <StatePanel v-else-if="mapId && !mapMissing && detailState === 'error'" kind="error" title="地图详情加载失败"
          :description="detailError" @retry="reloadDetail" />
        <p v-else-if="detail && !mapMissing && !pins.length" class="map-empty-note">这张地图还没有地点</p>
        <OfflineDownloadPanel v-if="['320100', '320500'].includes(city.code) && detail && !mapMissing && authState === 'ready'"
          :key="`${detail.id}:${user?.id ?? 'guest'}`" :map-id="detail.id" />
      </aside>
      <button ref="sidebarToggle" class="sidebar-toggle" type="button" :aria-expanded="!sidebarCollapsed" aria-controls="map-sidebar"
        :aria-label="sidebarCollapsed ? '展开地图侧栏' : '收起地图侧栏'" :title="sidebarCollapsed ? '展开地图侧栏' : '收起地图侧栏'"
        @click="setSidebarCollapsed(!sidebarCollapsed)">
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="m14 6-6 6 6 6" /></svg>
      </button>
      <BasemapViewport ref="viewport" :key="city.id" :city="city" :pins="pins"
        :selected-pin-id="selectedPinId" :draft-pin="pinEditing.coordinates.value"
        :placing="!!guidePickingPlace || pinEditing.phase.value === 'placing'" :pin-menu="pinMenu" :guide-preview="guidePreviewPoints"
        :placing-label="guidePickingPlace ? `点击地图空白处为「${guidePickingPlace}」选点` : undefined"
        @select-pin="selectPin" @pick="pickMapPoint" @move-draft="pinEditing.moveTo"
        @add-pin="startPinPlacement" @import-guide="guideImport.show">
        <template #cancel-placement>
          <button v-if="guidePickingPlace" type="button" class="text-link" @click="cancelGuidePicking">取消选点</button>
          <button v-else type="button" class="text-link" @click="cancelPinEditing">取消放置</button>
        </template>
        <div class="map-pin-notice" role="status">
          <span v-if="pinEditing.notice.value">{{ pinEditing.notice.value }}</span>
        </div>
        <MapPinWindowLayer v-if="mapId || canImportGuide" :key="mapId || `city:${cityId}`" ref="windowLayer"
          :minimized="minimizedWindows" @restore="restoreWindow">
          <template #default="{ layout }">
            <FloatingPinCard v-if="canImportGuide && guideWindowOrder" :id="GUIDE_WINDOW" :title="guideTitle" :layout="layout"
              :active="activeWindowId === GUIDE_WINDOW" :stack-order="guideWindowOrder" :offset="16"
              :minimized="!guideImport.open.value" @close="closeGuideImport" @activate="raiseGuideWindow" @minimize="minimizeGuideWindow">
              <template #default="{ getBounds }">
                <GuideImportPanel v-model:guide-url="guideDraft.url" v-model:guide-text="guideDraft.text"
                  v-model:show-text="guideDraft.showText" v-model:editing="guideDraft.editing"
                  :task="guideEntry?.task" :busy="guideEntry?.busy ?? false" :stopping="guideEntry?.stopping ?? false"
                  :drafts="guideEntry?.drafts ?? []" :pins="pins" :picking-place="guidePickingPlace"
                  :map-draft="guideEntry?.mapDraft" :city-task="!mapId" :created-map="guideEntry?.saved?.map"
                  :saving="guideEntry?.confirming ?? false" :saved-count="guideEntry?.saved?.pins.length ?? 0"
                  :error="guideEntry?.stopError || guideEntry?.error || ''" :confirm-error="guideEntry?.confirmError ?? ''"
                  :can-resume="!!guideEntry?.error && !guideEntry.busy && isActiveGuideImport(guideEntry.task)"
                  @submit="guideImport.submit" @resume="guideImport.resume" @stop="guideImport.stop"
                  @candidate="(draft, candidate) => chooseGuideCandidate(draft, candidate, getBounds())"
                  @pick="startGuidePicking" @confirm="saveGuidePins" />
              </template>
            </FloatingPinCard>
            <FloatingPinCard v-for="entry in pinWindows" :id="entry.id" :key="entry.id" :layout="layout"
              :pin="pinById.get(entry.id)?.pin" :number="pinById.get(entry.id)?.number ?? 0"
              :active="entry.id === activeWindowId" :stack-order="entry.order" :offset="entry.offset" :minimized="entry.minimized"
              :editable="canEditPins && pinEditing.phase.value === 'idle'"
              :editor-title="entry.id === editingWindowId ? editorTitle : undefined"
              :busy="entry.id === editingWindowId && pinEditing.busy.value"
              @close="closeWindow(entry.id)" @edit-pin="editPin(entry.id)"
              @activate="raiseWindow(entry.id)" @minimize="minimizeWindow(entry)">
              <template #editor>
                <PinEditingPanel v-if="pinEditing.coordinates.value"
                  v-model:name="pinEditing.fields.value.name" v-model:description="pinEditing.fields.value.description"
                  v-model:confirming-delete="pinEditing.confirmingDelete.value"
                  :existing="pinEditing.target.value?.kind === 'edit'" :coordinates="pinEditing.coordinates.value"
                  :busy="pinEditing.busy.value" :error="pinEditing.error.value"
                  :image-preview="pinEditing.imagePreview.value" :image-error="pinEditing.imageError.value"
                  @choose-image="pinEditing.chooseImage" @clear-image="pinEditing.clearImage"
                  @cancel="cancelPinEditing" @save="pinEditing.save" @delete="pinEditing.remove" />
              </template>
            </FloatingPinCard>
          </template>
        </MapPinWindowLayer>
      </BasemapViewport>
    </div>
  </div>
</template>
