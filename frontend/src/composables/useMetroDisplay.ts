import { computed, ref, watch } from 'vue'
import { mapPreferences } from '../features/settings/mapPreferences'
import type { MetroDisplayOptions } from '../lib/basemap/metro'

// 地图内的临时开关和选线留在当前会话，设置页修改的默认开关会立即应用。
const enabled = ref(mapPreferences.value.showMetro)
const hiddenByCity = ref<Record<string, readonly string[]>>({})
watch(() => mapPreferences.value.showMetro, (value) => { enabled.value = value })

export function useMetroDisplay(cityCode: () => string) {
  const metroDisplay = computed<MetroDisplayOptions>(() => ({
    enabled: enabled.value,
    hiddenLineRefs: hiddenByCity.value[cityCode()] ?? [],
  }))
  function setMetroDisplay(value: MetroDisplayOptions) {
    enabled.value = value.enabled
    hiddenByCity.value = { ...hiddenByCity.value, [cityCode()]: [...value.hiddenLineRefs] }
  }
  return { metroDisplay, setMetroDisplay }
}
