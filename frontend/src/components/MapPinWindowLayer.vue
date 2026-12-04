<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import '../styles/components/FloatingPinCard.css'

defineProps<{ minimized: { id: string; title: string }[] }>()
defineEmits<{ restore: [id: string] }>()

// 浮窗共用一个测量区域，收起列表始终对齐地图右下角的控件。
const narrowMedia = window.matchMedia('(max-width: 720px)')
const narrow = ref(narrowMedia.matches)
const anchor = ref<HTMLElement | null>(null)
const area = ref<HTMLElement | null>(null)
const plane = ref<HTMLElement | null>(null)
const dock = ref<HTMLElement | null>(null)
const geometry = shallowRef({ width: 0, height: 0, mapRight: 0, mapTop: 0, rightInset: 0, bottomInset: 0, mapHeight: 0 })
const layout = computed(() => ({ ...geometry.value, narrow: narrow.value }))
let observer: ResizeObserver | undefined

function measure() {
  if (!anchor.value || !area.value || !plane.value) return
  const map = anchor.value.getBoundingClientRect()
  const layer = area.value.getBoundingClientRect()
  const cards = plane.value.getBoundingClientRect()
  geometry.value = {
    width: plane.value.clientWidth,
    height: plane.value.clientHeight,
    mapRight: Math.round(map.right - cards.left),
    mapTop: Math.round(map.top - cards.top),
    rightInset: layer.right - map.right,
    bottomInset: layer.bottom - map.bottom,
    mapHeight: map.height,
  }
}

function changeMode(event: MediaQueryListEvent) {
  narrow.value = event.matches
  void nextTick(measure)
}

onMounted(() => {
  if (!anchor.value || !plane.value) return
  measure()
  observer = new ResizeObserver(measure)
  observer.observe(anchor.value)
  observer.observe(plane.value)
  narrowMedia.addEventListener('change', changeMode)
  window.addEventListener('scroll', measure, { passive: true })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  narrowMedia.removeEventListener('change', changeMode)
  window.removeEventListener('scroll', measure)
})

function focusWindow(id: string) {
  plane.value?.querySelector<HTMLElement>(`#pin-window-${CSS.escape(id)}`)?.focus({ preventScroll: true })
}

function focusMinimized(id: string) {
  if (!dock.value) return
  dock.value.scrollTop = 0
  dock.value.querySelector<HTMLButtonElement>(`[data-window-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true })
}

function measureTitle(event: MouseEvent | FocusEvent) {
  const button = event.currentTarget as HTMLButtonElement
  const label = button.querySelector<HTMLElement>('.floating-pin-restore-label')
  const text = label?.firstElementChild as HTMLElement | null
  if (!label || !text) return
  const overflow = Math.max(text.scrollWidth, text.offsetWidth) - label.clientWidth
  button.toggleAttribute('data-title-overflow', overflow > 0)
  if (overflow <= 0) return
  // 前一段匀速滚动，剩余 1.5 秒停在末尾，再开始下一轮。
  const scrollDuration = (1 + overflow / 80) / 0.75
  const loopDuration = scrollDuration + 1.5
  button.style.setProperty('--title-offset', `${-overflow}px`)
  button.style.setProperty('--title-duration', `${loopDuration}s`)
  button.style.setProperty('--title-scroll-end', `${100 * scrollDuration / loopDuration}%`)
}

defineExpose({ focusWindow, focusMinimized })
</script>

<template>
  <span ref="anchor" class="floating-pin-anchor" aria-hidden="true"></span>
  <Teleport to="body" :disabled="narrow">
    <div ref="area" class="floating-pin-area" :class="{ 'floating-pin-area--narrow': narrow }"
      :style="{ '--pin-dock-right-inset': `${geometry.rightInset}px`, '--pin-dock-bottom-inset': `${geometry.bottomInset}px`, '--pin-map-height': `${geometry.mapHeight}px` }"
      @mousedown.stop @touchstart.stop>
      <div ref="plane" class="floating-pin-plane">
        <slot :layout="layout" />
      </div>
      <div v-if="minimized.length" ref="dock" class="floating-pin-dock" role="group" aria-label="已收起的图钉浮窗">
        <button v-for="item in minimized" :key="item.id" type="button"
          class="button button--secondary floating-pin-restore" :data-window-id="item.id"
          :aria-label="`恢复浮窗 ${item.title}`" :title="item.title"
          @mouseenter="measureTitle" @focus="measureTitle" @click="$emit('restore', item.id)">
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M18 10a6 6 0 1 0-12 0c0 4.5 6 10 6 10s6-5.5 6-10Z" />
            <circle cx="12" cy="10" r="2" />
          </svg>
          <span class="floating-pin-restore-label"><span>{{ item.title }}</span></span>
        </button>
      </div>
    </div>
  </Teleport>
</template>
