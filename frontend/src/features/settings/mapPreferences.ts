import { readonly, shallowRef } from 'vue'

export type SidebarMode = 'auto' | 'expanded' | 'collapsed'

interface MapPreferences {
  showMetro: boolean
  sidebarMode: SidebarMode
}

const storageKey = 'guidepins.map-preferences'
const defaults: MapPreferences = { showMetro: true, sidebarMode: 'auto' }

function readPreferences(): MapPreferences {
  try {
    const stored = JSON.parse(window.localStorage.getItem(storageKey) ?? 'null') as Partial<MapPreferences> | null
    const sidebarMode = stored?.sidebarMode
    return {
      showMetro: typeof stored?.showMetro === 'boolean' ? stored.showMetro : defaults.showMetro,
      sidebarMode: sidebarMode === 'expanded' || sidebarMode === 'collapsed' ? sidebarMode : defaults.sidebarMode,
    }
  } catch {
    return defaults
  }
}

// 地图和设置页共用同一份偏好，刷新时从当前浏览器恢复。
const preferences = shallowRef(readPreferences())
export const mapPreferences = readonly(preferences)

export function updateMapPreferences(changes: Partial<MapPreferences>): boolean {
  const next = { ...preferences.value, ...changes }
  preferences.value = next
  try {
    window.localStorage.setItem(storageKey, JSON.stringify(next))
    return true
  } catch {
    // 禁用存储时仍应用本次调整，由设置页提示无法跨刷新保存。
    return false
  }
}
