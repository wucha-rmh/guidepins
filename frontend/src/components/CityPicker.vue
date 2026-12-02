<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCities } from '../composables/useCities'
import { provinceCodeOf, provinceNameOf } from '../lib/provinces'
import type { City } from '../types/city'
import '../styles/components/CityPicker.css'

// 只负责入口附近的省市选择；目录仍由既有 composable 读取，城市选择仍由路由表示。
const { cities, state, error, reload } = useCities()
const route = useRoute()
const router = useRouter()
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const open = ref(false)
const above = ref(false)
const maxHeight = ref(400)
const province = ref('')
const provinces = computed(() => {
  const groups = new Map<string, { code: string; name: string; cities: City[] }>()
  for (const city of cities.value) {
    const code = provinceCodeOf(city.code)
    if (!code) continue
    const group = groups.get(code) ?? { code, name: provinceNameOf(code), cities: [] }
    group.cities.push(city)
    groups.set(code, group)
  }
  return [...groups.values()].sort((a, b) => a.code.localeCompare(b.code))
})
const available = computed(() => provinces.value.find(item => item.code === province.value)?.cities ?? [])

function close(focus = false) {
  open.value = false
  if (focus) trigger.value?.focus()
}
function position() {
  if (!open.value || !trigger.value) return
  const rect = trigger.value.getBoundingClientRect()
  const below = window.innerHeight - rect.bottom - 24
  const top = rect.top - 24
  above.value = below < 160 && top > below
  maxHeight.value = Math.max(160, Math.min(420, above.value ? top : below))
}
async function toggle() {
  if (open.value) { close(); return }
  province.value = provinces.value.length === 1 ? provinces.value[0]!.code : ''
  open.value = true
  position()
  await nextTick()
  panel.value?.querySelector<HTMLElement>('select, .city-choice, button')?.focus({ preventScroll: true })
}
function enter(city: City) {
  close()
  void router.push({ name: 'city-map', params: { cityId: city.id }, query: route.query.tab === 'mine' ? { tab: 'mine' } : {} })
}
function outside(event: Event) {
  if (open.value && event.target instanceof Node && !root.value?.contains(event.target)) close()
}
function escape(event: KeyboardEvent) {
  if (open.value && event.key === 'Escape') { event.preventDefault(); close(true) }
}
watch(() => route.fullPath, () => close())
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  document.addEventListener('focusin', outside)
  document.addEventListener('keydown', escape)
  window.addEventListener('resize', position)
  window.addEventListener('scroll', position, true)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('focusin', outside)
  document.removeEventListener('keydown', escape)
  window.removeEventListener('resize', position)
  window.removeEventListener('scroll', position, true)
})
</script>

<template>
  <div ref="root" class="city-picker">
    <button ref="trigger" class="button button--primary city-select-button" type="button" :disabled="state === 'loading'"
      aria-haspopup="dialog" :aria-expanded="open" aria-controls="city-picker-panel" @click="toggle">
      {{ state === 'loading' ? '正在加载城市…' : '选择城市' }}
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path :d="open ? 'm6 15 6-6 6 6' : 'm6 9 6 6 6-6'" /></svg>
    </button>
    <div v-if="open" id="city-picker-panel" ref="panel" class="city-picker-panel" :class="{ 'city-picker-panel--above': above }"
      role="dialog" aria-modal="false" aria-labelledby="city-picker-title" :style="{ maxHeight: `${maxHeight}px` }">
      <header class="city-picker-head">
        <h2 id="city-picker-title" class="visually-hidden">选择城市</h2>
        <label v-if="state === 'ready' && cities.length" class="city-picker-province"><span>省份</span><select v-model="province"><option value="">请选择省份</option><option v-for="item in provinces" :key="item.code" :value="item.code">{{ item.name }}</option></select></label>
        <span v-else>选择城市</span>
        <button class="text-link" type="button" @click="close(true)">收起</button>
      </header>
      <div v-if="state === 'error'" class="city-picker-feedback" role="alert"><p>{{ error }}</p><button class="text-link" type="button" @click="reload">重新加载</button></div>
      <p v-else-if="state === 'loading'" class="form-help" role="status">正在加载城市…</p>
      <p v-else-if="!cities.length" class="form-help">暂无可选城市</p>
      <template v-else>
        <div v-if="available.length" class="city-choice-grid" role="group" aria-label="选择城市">
          <button v-for="city in available" :key="city.id" type="button" class="city-choice" @click="enter(city)">{{ city.name }}</button>
        </div>
        <p v-else class="form-help">选择省份后查看已开放的城市</p>
      </template>
    </div>
  </div>
</template>
