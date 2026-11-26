<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuth } from '../composables/useAuth'
import MyMapsPanel from '../components/MyMapsPanel.vue'
import MapSettingsPanel from '../components/MapSettingsPanel.vue'
import { useOwnedMaps } from '../composables/useOwnedMaps'
import type { ManagedMap } from '../types/mapManagement'
import '../components/MapManagement.css'
import PinEditingPanel from '../components/PinEditingPanel.vue'
import { usePinEditing } from '../composables/usePinEditing'
import '../components/PinEditingPanel.css'
import GuidePanel from '../components/GuidePanel.vue'
import { useGuides } from '../composables/useGuides'
import '../components/GuidePanel.css'
import '../components/MapDetailPanel.css'
import BasemapViewport from '../components/BasemapViewport.vue'
import { useCities } from '../composables/useCities'
import MapDetailPanel from '../components/MapDetailPanel.vue'
import PublicMapPanel from '../components/PublicMapPanel.vue'
import type { MapPin } from '../types/publicMap'
import { usePublicMapDetail } from '../composables/usePublicMapDetail'
import { usePublicMaps } from '../composables/usePublicMaps'
import StatePanel from '../components/StatePanel.vue'
import OfflineDownloadPanel from '../components/OfflineDownloadPanel.vue'

const props = defineProps<{ personalMapsRequest?: number }>()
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
const ownedMap = computed(() => owned.maps.value.find((map) => map.id === mapId.value))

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

// 地图图钉与单地点卡片共用选中状态；新地点一律从摘要开始披露。
const selectedPinId = ref('')
const placeExpanded = ref(false)
const placeGuideId = ref('')
const selectedPin = computed(() => pins.value.find(pin => pin.id === selectedPinId.value))
const selectedPinNumber = computed(() => pins.value.findIndex(pin => pin.id === selectedPinId.value) + 1)
const viewport = ref<InstanceType<typeof BasemapViewport> | null>(null)
watch(() => detail.value?.id, () => { selectedPinId.value = '' })
watch(selectedPinId, () => { placeExpanded.value = false; placeGuideId.value = '' })
watch(pins, () => { if (!selectedPin.value) selectedPinId.value = '' })

// 图钉编辑状态集中在这里；编辑期间隐藏浏览卡片，普通点选不打断草稿。
const pinEditing = usePinEditing({
  mapId: () => mapId.value,
  onSaved: async (pin) => {
    // 重新读取会暂时清空详情；等服务端结果恢复后再选中，避免保存后卡片消失。
    const savedMapId = mapId.value
    await reloadDetail()
    if (detail.value?.id === savedMapId && pins.value.some(item => item.id === pin.id)) selectedPinId.value = pin.id
    void owned.refresh()
  },
  onDeleted: (pinId) => {
    if (selectedPinId.value === pinId) selectedPinId.value = ''
    void reloadDetail()
    void owned.refresh()
  },
})
const editingPin = computed(() => {
  const target = pinEditing.target.value
  if (!target || target.kind !== 'edit') return null
  return detail.value?.pins.find((pin) => pin.id === target.pinId) ?? null
})

async function editPin(pinId: string) {
  const pin = detail.value?.pins.find((item) => item.id === pinId)
  if (!pin) return
  selectedPinId.value = pin.id
  pinEditing.startEditing(pin)
  await setSidebarCollapsed(false)
  await nextTick()
  const field = sidebar.value?.querySelector<HTMLInputElement>('#pin-editing-name')
  field?.scrollIntoView({ block: 'nearest' })
  field?.focus({ preventScroll: true })
}

// 地图被切换、关闭或失去编辑权限时，放弃未保存的草稿，避免误写到另一张地图。
watch(() => detail.value?.id, () => { pinEditing.cancel() })
watch(canEditPins, (allowed) => { if (!allowed) pinEditing.cancel() })

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || pinEditing.phase.value === 'idle') return
  pinEditing.cancel()
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

const sidebarCollapsed = ref(false)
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
watch(cityId, () => { sidebarScrollTop = 0; sidebarCollapsed.value = false })
watch(() => props.personalMapsRequest, () => { void setSidebarCollapsed(false) })
watch(mine, (value) => { if (value) void setSidebarCollapsed(false) })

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

function selectPin(pinId: string) {
  if (pinEditing.phase.value !== 'idle') return
  selectedPinId.value = pinId
}

/** 从攻略点选时定位地点并展开地图侧的单地点卡片。 */
function focusPin(pinId: string) {
  if (pinEditing.phase.value !== 'idle') return
  selectedPinId.value = pinId
  viewport.value?.flyToPin(pinId)
}

function closePlace() {
  selectedPinId.value = ''
  viewport.value?.focusCanvas()
}

// 攻略写完后图钉内嵌的出处摘要也会变，因此重新读取详情并刷新个人地图的更新时间。
function guideChanged() {
  void reloadDetail()
  void owned.refresh()
}
// 页面持有攻略资源，侧栏写入与卡片阅读始终使用同一份结果。
const guideResource = useGuides({
  mapId: () => detail.value && !mapMissing.value ? detail.value.id : '',
  onChanged: guideChanged,
})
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
      <span v-else class="workspace-hint"><span aria-hidden="true"></span>自由探索，从这里开始</span>
    </header>
    <div class="map-workspace" :class="{ 'map-workspace--sidebar-collapsed': sidebarCollapsed }">
      <aside v-show="!sidebarCollapsed" id="map-sidebar" ref="sidebar" class="map-sidebar" aria-label="地图列表与详情">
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
          :selected-map-id="mapId" @retry="owned.reload" @created="createdMap" />
        <StatePanel v-if="mapId && authState === 'loading'" kind="loading" title="正在确认地图访问权限" description="登录状态恢复后自动读取地图。" />
        <StatePanel v-else-if="mapId && authState === 'error'" kind="error" title="无法确认地图访问权限" :description="authError" @retry="restore" />
        <StatePanel v-else-if="mapMissing" kind="empty" title="找不到这张地图" description="地图可能不存在、不可访问，或不属于当前城市。">
          <RouterLink v-if="!user" class="text-link" :to="loginRoute">如果这是你的私人地图，请先登录</RouterLink>
          <RouterLink class="text-link" :to="{ name: 'city-map', params: { cityId }, query: mine ? { tab: 'mine' } : {} }">返回城市底图</RouterLink>
        </StatePanel>
        <MapSettingsPanel v-else-if="detail && (ownedMap || adminCanRename)" :key="`${detail.id}:${user?.id}`" :map="detail" :owned="ownedMap"
          :admin-can-rename="adminCanRename" @updated="updatedMap" />
        <PinEditingPanel v-if="canEditPins && detail" :phase="pinEditing.phase.value" :target="pinEditing.target.value"
          :coordinates="pinEditing.coordinates.value" :initial="editingPin" :busy="pinEditing.busy.value"
          :error="pinEditing.error.value" :notice="pinEditing.notice.value"
          @place="pinEditing.startPlacing" @cancel="pinEditing.cancel"
          @save="(values) => pinEditing.save(values.name, values.description)" @delete="pinEditing.remove" />
        <GuidePanel v-if="detail && !mapMissing" :map-id="detail.id" :pins="pins" :editable="canEditPins"
          :resource="guideResource" @focus-pin="focusPin" />
        <StatePanel v-if="mapId && !mapMissing && detailState === 'loading'" kind="loading" title="正在加载地图详情" description="读取地点信息，请稍候" />
        <StatePanel v-else-if="mapId && !mapMissing && detailState === 'error'" kind="error" title="地图详情加载失败"
          :description="detailError" @retry="reloadDetail" />
        <p v-else-if="detail && !mapMissing && !pins.length" class="map-empty-note">这张地图还没有地点</p>
        <OfflineDownloadPanel v-if="city.code === '320100' && detail && !mapMissing && authState === 'ready'"
          :key="`${detail.id}:${user?.id ?? 'guest'}`" :map-id="detail.id" />
        <div v-if="!mapId" class="sidebar-note"><h3>先随意逛逛，也很好。</h3><p>拖动地图发现街巷，或选一张地图，沿着地点慢慢探索。</p></div>
      </aside>
      <button ref="sidebarToggle" class="sidebar-toggle" type="button" :aria-expanded="!sidebarCollapsed" aria-controls="map-sidebar"
        :aria-label="sidebarCollapsed ? '展开地图侧栏' : '收起地图侧栏'" :title="sidebarCollapsed ? '展开地图侧栏' : '收起地图侧栏'"
        @click="setSidebarCollapsed(!sidebarCollapsed)">
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="m14 6-6 6 6 6" /></svg>
      </button>
      <BasemapViewport ref="viewport" :key="city.id" :city="city" :pins="pins"
        :selected-pin-id="selectedPinId" :draft-pin="pinEditing.coordinates.value"
        :placing="pinEditing.phase.value === 'placing'"
        @select-pin="selectPin" @pick="pinEditing.placeAt" @move-draft="pinEditing.moveTo">
        <MapDetailPanel v-if="selectedPin && pinEditing.phase.value === 'idle'" :key="selectedPin.id"
          :pin="selectedPin" :number="selectedPinNumber" :expanded="placeExpanded" :guide-id="placeGuideId"
          :guides="guideResource.guides.value" :guide-state="guideResource.state.value" :guide-error="guideResource.error.value"
          :pins="pins" :editable="canEditPins" @close="closePlace" @expand="placeExpanded = true"
          @collapse="placeExpanded = false" @open-guide="placeGuideId = $event" @back="placeGuideId = ''"
          @retry-guides="guideResource.reload" @edit-pin="editPin(selectedPin.id)" @focus-pin="focusPin" />
      </BasemapViewport>
    </div>
  </div>
</template>
