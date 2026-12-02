import { computed, ref } from 'vue'
import type { MetroDisplayOptions } from '../lib/basemap/metro'

// 只保留本次浏览的显示偏好，跨城市和视口重建共用；刷新恢复默认，不写浏览器存储。
const enabled = ref(true)
const hiddenByCity = ref<Record<string, readonly string[]>>({})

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
