<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuth } from '../composables/useAuth'
import MyMapsPanel from '../components/MyMapsPanel.vue'
import MapSettingsPanel from '../components/MapSettingsPanel.vue'
import { useOwnedMaps } from '../composables/useOwnedMaps'
import type { ManagedMap } from '../types/mapManagement'
import '../styles/components/MapManagement.css'
import PinEditingPanel from '../components/PinEditingPanel.vue'
import { usePinEditing } from '../composables/usePinEditing'
import '../styles/components/PinEditingPanel.css'
import '../styles/components/MapDetailPanel.css'
import BasemapViewport from '../components/BasemapViewport.vue'
import { useCities } from '../composables/useCities'
import FloatingPinCard from '../components/FloatingPinCard.vue'
import PublicMapPanel from '../components/PublicMapPanel.vue'
import type { MapPin } from '../types/publicMap'
import { usePublicMapDetail } from '../composables/usePublicMapDetail'
import { usePublicMaps } from '../composables/usePublicMaps'
import StatePanel from '../components/StatePanel.vue'
import OfflineDownloadPanel from '../components/OfflineDownloadPanel.vue'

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

// 地图图钉与浮窗共用选中状态。
const selectedPinId = ref('')
const selectedPin = computed(() => pins.value.find(pin => pin.id === selectedPinId.value))
const selectedPinNumber = computed(() => pins.value.findIndex(pin => pin.id === selectedPinId.value) + 1)
const viewport = ref<InstanceType<typeof BasemapViewport> | null>(null)
watch(() => detail.value?.id, () => { selectedPinId.value = '' })
watch(pins, () => { if (!selectedPin.value) selectedPinId.value = '' })

// 编辑和详情共用浮窗，地图点选只在放置模式下写入草稿坐标。
const pinEditing = usePinEditing({
  mapId: () => mapId.value,
  onSaved: async (pin) => {
    // 重新读取会暂时清空详情；等服务端结果恢复后再选中，避免保存后卡片消失。
    const savedMapId = mapId.value
    await reloadDetail()
    if (detail.value?.id === savedMapId && pins.value.some(item => item.id === pin.id)) selectPin(pin.id)
    void owned.refresh()
  },
  onDeleted: (pinId) => {
    if (selectedPinId.value === pinId) selectedPinId.value = ''
    void reloadDetail()
    void owned.refresh()
  },
})
const editorTitle = computed(() => {
  if (!canEditPins.value || !detail.value || mapMissing.value || pinEditing.phase.value !== 'editing') return
  return pinEditing.target.value?.kind === 'edit' ? '编辑图钉' : '新增图钉'
})

function editPin() {
  if (canEditPins.value && selectedPin.value) pinEditing.startEditing(selectedPin.value)
}

function startPinPlacement() {
  if (!canEditPins.value || !detail.value || mapMissing.value) return
  pinEditing.startPlacing()
  if (narrowLayout.matches) void setSidebarCollapsed(true)
  viewport.value?.focusCanvas()
}

function cancelPinEditing() {
  if (pinEditing.busy.value) return
  pinEditing.cancel()
  if (!selectedPin.value) viewport.value?.focusCanvas()
}

// 丢失可见性或写权限时立即移除表单，忽略旧写请求的返回结果。
watch(canEditPins, (allowed) => { if (!allowed) pinEditing.discard() })
watch(mapMissing, (missing) => { if (missing) pinEditing.discard() })

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  if (pinEditing.phase.value !== 'idle') cancelPinEditing()
  else if (selectedPin.value) closePlace()
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

const narrowLayout = window.matchMedia('(max-width: 720px)')
const sidebarCollapsed = ref(narrowLayout.matches)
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
  if (pinId && narrowLayout.matches) void setSidebarCollapsed(true)
}

function closePlace() {
  selectedPinId.value = ''
  viewport.value?.focusCanvas()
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
          :selected-map-id="mapId" @retry="owned.reload" @created="createdMap" />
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
        <OfflineDownloadPanel v-if="city.code === '320100' && detail && !mapMissing && authState === 'ready'"
          :key="`${detail.id}:${user?.id ?? 'guest'}`" :map-id="detail.id" />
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
        <template #pin-tools>
          <div v-if="canEditPins && detail && !mapMissing && !editorTitle" class="map-pin-tools">
            <button v-if="pinEditing.phase.value === 'placing'" type="button" class="button button--secondary"
              @click="cancelPinEditing">取消放置</button>
            <button v-else type="button" class="button button--secondary" :disabled="pinEditing.busy.value"
              @click="startPinPlacement"><span aria-hidden="true">＋</span> 新增图钉</button>
            <p v-if="pinEditing.notice.value" class="map-pin-notice" role="status">{{ pinEditing.notice.value }}</p>
          </div>
        </template>
        <FloatingPinCard v-if="mapId" :key="mapId"
          :pin="pinEditing.phase.value === 'placing' ? undefined : selectedPin"
          :number="pinEditing.target.value?.kind === 'create' ? 0 : selectedPinNumber"
          :editable="canEditPins" :editor-title="editorTitle" :busy="pinEditing.busy.value"
          @close="editorTitle ? cancelPinEditing() : closePlace()" @edit-pin="editPin">
          <template #editor>
            <PinEditingPanel v-if="editorTitle && pinEditing.coordinates.value"
              v-model:name="pinEditing.fields.value.name" v-model:description="pinEditing.fields.value.description"
              v-model:image-url="pinEditing.fields.value.imageUrl" v-model:confirming-delete="pinEditing.confirmingDelete.value"
              :existing="pinEditing.target.value?.kind === 'edit'" :coordinates="pinEditing.coordinates.value"
              :busy="pinEditing.busy.value" :error="pinEditing.error.value"
              @cancel="cancelPinEditing" @save="pinEditing.save" @delete="pinEditing.remove" />
          </template>
        </FloatingPinCard>
      </BasemapViewport>
    </div>
  </div>
</template>
