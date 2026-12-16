<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { mapPreferences, updateMapPreferences, type SidebarMode } from '../features/settings/mapPreferences'
import ProfileSettings from '../features/settings/ProfileSettings.vue'
import { mapReturnPath } from '../lib/personalNavigation'
import './SettingsPage.css'

const route = useRoute()
const returnMap = computed(() => mapReturnPath(route.query.from))
const settingsQuery = computed(() => returnMap.value ? { from: returnMap.value } : {})
const showingProfile = computed(() => route.name === 'settings-profile')
const storageFailed = ref(false)
const sidebarOptions: { mode: SidebarMode; label: string }[] = [
  { mode: 'auto', label: '自动' },
  { mode: 'expanded', label: '展开' },
  { mode: 'collapsed', label: '收起' },
]

function changeMetro(event: Event) {
  const showMetro = (event.currentTarget as HTMLInputElement).checked
  storageFailed.value = !updateMapPreferences({ showMetro })
}

function changeSidebar(event: Event) {
  const sidebarMode = (event.currentTarget as HTMLSelectElement).value as SidebarMode
  storageFailed.value = !updateMapPreferences({ sidebarMode })
}
</script>

<template>
  <div class="settings-page">
    <aside class="settings-navigation">
      <RouterLink class="back-link" :to="returnMap ?? '/'">
        <span aria-hidden="true">←</span>{{ returnMap ? '返回地图' : '返回城市目录' }}
      </RouterLink>
      <h1>设置</h1>
      <nav aria-label="设置分类">
        <RouterLink class="settings-nav-item" :to="{ name: 'settings-profile', query: settingsQuery }">
          个人资料
        </RouterLink>
        <RouterLink class="settings-nav-item" :to="{ name: 'settings', query: settingsQuery }">
          地图显示
        </RouterLink>
      </nav>
    </aside>

    <ProfileSettings v-if="showingProfile" />
    <section v-else class="settings-content" aria-labelledby="map-settings-heading">
      <header class="settings-section-heading">
        <h2 id="map-settings-heading">地图显示</h2>
      </header>

      <div class="settings-card">
        <label class="settings-row settings-row--toggle">
          <span>
            <span id="metro-setting-label" class="settings-label">默认显示地铁</span>
            <span id="metro-setting-help" class="settings-help">在有地铁数据的城市显示线路和站点。</span>
          </span>
          <span class="settings-switch">
            <input type="checkbox" role="switch" :checked="mapPreferences.showMetro"
              aria-labelledby="metro-setting-label" aria-describedby="metro-setting-help" @change="changeMetro" />
            <span class="settings-switch-track" aria-hidden="true"></span>
          </span>
        </label>

        <div class="settings-row">
          <div>
            <label class="settings-label" for="sidebar-mode">侧栏初始状态</label>
            <p id="sidebar-setting-help" class="settings-help">选择自动时，侧栏会根据屏幕宽度调整。</p>
          </div>
          <select id="sidebar-mode" class="settings-select" :value="mapPreferences.sidebarMode"
            aria-describedby="sidebar-setting-help" @change="changeSidebar">
            <option v-for="option in sidebarOptions" :key="option.mode" :value="option.mode">{{ option.label }}</option>
          </select>
        </div>
      </div>

      <p v-if="storageFailed" class="form-error" role="status">
        当前浏览器无法保存偏好，此次打开期间仍会生效。
      </p>
    </section>
  </div>
</template>
