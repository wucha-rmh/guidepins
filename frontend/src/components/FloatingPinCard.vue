<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import VueDraggableResizable, { type HandleType } from 'vue-draggable-resizable'
import type { MapPin } from '../types/publicMap'
import MapDetailPanel from './MapDetailPanel.vue'
import '../styles/components/FloatingPinCard.css'

const props = defineProps<{
  pin?: MapPin
  number: number
  editable: boolean
  editorTitle?: string
  busy?: boolean
}>()
const emit = defineEmits<{ close: []; editPin: [] }>()

type CardRect = { x: number; y: number; width: number; height: number }

const DEFAULT_WIDTH = 440
const MIN_WIDTH = 256
const MIN_HEIGHT = 120
const desktopHandles: HandleType[] = ['tl', 'tm', 'tr', 'mr', 'br', 'bm', 'bl', 'ml']
const narrowHandles: HandleType[] = ['tm']

const narrowMedia = window.matchMedia('(max-width: 720px)')
const narrow = ref(narrowMedia.matches)
const area = ref<HTMLElement | null>(null)
const mapAnchor = ref<HTMLElement | null>(null)
const bounds = shallowRef({ width: 0, height: 0 })
const anchor = shallowRef({ right: 0, top: 0 })
const desktopPosition = shallowRef<Pick<CardRect, 'x' | 'y'>>()
const desktopSize = shallowRef<Pick<CardRect, 'width' | 'height'>>()
const narrowHeight = ref<number>()
const initialHeight = ref<number>()
const revision = ref(0)
let observer: ResizeObserver | undefined

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(value, maximum))
}

function preferenceHeight() {
  if (props.pin?.imageUrl) return props.editable ? 450 : 410
  if (props.pin?.description) return props.editable ? 208 : 168
  return MIN_HEIGHT
}

const minWidth = computed(() => Math.min(MIN_WIDTH, bounds.value.width))
const minHeight = computed(() => Math.min(props.editorTitle ? 230 : MIN_HEIGHT, bounds.value.height))
const rect = computed<CardRect>(() => {
  const { width, height } = bounds.value
  const preferredHeight = props.editorTitle ? 520 : initialHeight.value ?? MIN_HEIGHT
  if (narrow.value) {
    const preferred = Math.min(preferredHeight, Math.round(height * (props.editorTitle ? .85 : .65)))
    const cardHeight = clamp(narrowHeight.value ?? preferred, minHeight.value, height)
    return { x: 0, y: height - cardHeight, width, height: cardHeight }
  }

  const cardWidth = clamp(desktopSize.value?.width ?? DEFAULT_WIDTH, minWidth.value, width)
  const cardHeight = clamp(desktopSize.value?.height ?? preferredHeight, minHeight.value, height)
  return {
    x: clamp(desktopPosition.value?.x ?? anchor.value.right - cardWidth, 0, width - cardWidth),
    y: clamp(desktopPosition.value?.y ?? anchor.value.top, 0, height - cardHeight),
    width: cardWidth,
    height: cardHeight,
  }
})

const visibleContent = computed(() => {
  if (bounds.value.width && bounds.value.height) return props.editorTitle || props.pin?.id
})

function focusCard() {
  area.value?.querySelector<HTMLElement>('.place-card')?.focus({ preventScroll: true })
}

watch(() => props.pin?.id, (id, previous) => {
  if (id && !previous && !desktopSize.value && narrowHeight.value === undefined) initialHeight.value = preferenceHeight()
}, { immediate: true })
watch(() => props.editorTitle, () => { revision.value++ })
watch(visibleContent, (content, previous) => {
  if (!content) return
  if (!previous) measure()
  if (props.editorTitle) area.value?.querySelector<HTMLInputElement>('#pin-editing-name')?.focus({ preventScroll: true })
  else focusCard()
}, { flush: 'post' })

function resetFrame() {
  const active = document.activeElement
  const focusedInCard = area.value?.contains(active)
  const focusedId = focusedInCard ? active?.id : ''
  const scrollSelector = props.editorTitle ? '.pin-editing-fields' : '.place-card-body'
  const scrollTop = area.value?.querySelector(scrollSelector)?.scrollTop ?? 0
  revision.value++
  // 重建外框以刷新组件内部边界，编辑内容由页面持有。
  void nextTick(() => {
    const scroller = area.value?.querySelector(scrollSelector)
    if (scroller) scroller.scrollTop = scrollTop
    if (!focusedInCard) return
    const field = focusedId ? document.getElementById(focusedId) : null
    if (field && area.value?.contains(field)) field.focus({ preventScroll: true })
    else focusCard()
  })
}

function measure() {
  if (!area.value || !mapAnchor.value) return
  const { left, top } = area.value.getBoundingClientRect()
  const map = mapAnchor.value.getBoundingClientRect()
  anchor.value = { right: Math.round(map.right - left - 16), top: Math.round(map.top - top + 108) }
  const next = { width: area.value.clientWidth, height: area.value.clientHeight }
  const previous = bounds.value
  if (previous.width === next.width && previous.height === next.height) return
  bounds.value = next
  resetFrame()
}

function changeMode(event: MediaQueryListEvent) {
  narrow.value = event.matches
  void nextTick(measure)
}

onMounted(() => {
  if (!area.value || !mapAnchor.value) return
  measure()
  observer = new ResizeObserver(measure)
  observer.observe(area.value)
  observer.observe(mapAnchor.value)
  narrowMedia.addEventListener('change', changeMode)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  narrowMedia.removeEventListener('change', changeMode)
})

function rememberPosition(x: number, y: number) {
  desktopPosition.value = { x, y }
}

function rememberSize(x: number, y: number, width: number, height: number) {
  if (narrow.value) narrowHeight.value = height
  else {
    desktopPosition.value = { x, y }
    desktopSize.value = { width, height }
  }
}

function restoreDefault() {
  desktopPosition.value = undefined
  desktopSize.value = undefined
  narrowHeight.value = undefined
  initialHeight.value = preferenceHeight()
  measure()
  resetFrame()
}

// 焦点在卡片上时，方向键移动，Shift + 方向键调整大小。
function moveWithKeyboard(event: KeyboardEvent) {
  if (!(event.target instanceof HTMLElement) || !event.target.matches('.place-card')) return
  const dx = event.key === 'ArrowLeft' ? -16 : event.key === 'ArrowRight' ? 16 : 0
  const dy = event.key === 'ArrowUp' ? -16 : event.key === 'ArrowDown' ? 16 : 0
  if (!(dx || dy) || (narrow.value && (!event.shiftKey || !dy))) return
  event.preventDefault()
  const { x, y, width, height } = rect.value
  if (event.shiftKey) {
    const nextHeight = narrow.value ? height - dy : height + dy
    rememberSize(x, y,
      clamp(width + dx, minWidth.value, bounds.value.width - x),
      clamp(nextHeight, minHeight.value, narrow.value ? bounds.value.height : bounds.value.height - y))
  } else {
    rememberPosition(clamp(x + dx, 0, bounds.value.width - width), clamp(y + dy, 0, bounds.value.height - height))
  }
  resetFrame()
}
</script>

<template>
  <span ref="mapAnchor" class="floating-pin-anchor" aria-hidden="true"></span>
  <Teleport to="body" :disabled="narrow">
    <div ref="area" class="floating-pin-area" :class="{ 'floating-pin-area--narrow': narrow }"
      @mousedown.stop @touchstart.stop>
      <VueDraggableResizable v-if="visibleContent" :key="revision"
        class-name="floating-pin-window" class-name-handle="floating-pin-handle"
        :x="rect.x" :y="rect.y" :w="rect.width" :h="rect.height"
        :min-width="minWidth" :min-height="minHeight"
        :draggable="!narrow" :handles="narrow ? narrowHandles : desktopHandles"
        active parent prevent-deactivation drag-handle=".place-card-heading" drag-cancel="button"
        @drag-stop="rememberPosition" @resize-stop="rememberSize"
        @keydown="moveWithKeyboard" @touchcancel="resetFrame">
        <section class="place-card" tabindex="-1" aria-labelledby="place-heading" :aria-busy="busy || undefined"
          @keydown.esc.stop.prevent="emit('close')">
          <header class="place-card-heading" :class="{ 'place-card-heading--unnumbered': !number }">
            <span v-if="number" class="place-number" aria-hidden="true">{{ number }}</span>
            <h2 id="place-heading">{{ editorTitle || pin?.name }}</h2>
            <div class="place-card-controls">
              <button type="button" class="icon-button" aria-label="恢复默认位置和大小" title="恢复默认位置和大小"
                @click="restoreDefault">
                <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 11a8 8 0 1 1 2.3 6.7M4 5v6h6" /></svg>
              </button>
              <button type="button" class="icon-button" :aria-label="editorTitle ? '取消编辑' : '关闭地点详情'"
                :disabled="busy" @click="emit('close')">
                <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
              </button>
            </div>
          </header>
          <slot v-if="editorTitle" name="editor" />
          <MapDetailPanel v-else-if="pin" :key="pin.id" :pin="pin" :editable="editable" @edit-pin="emit('editPin')" />
        </section>
      </VueDraggableResizable>
    </div>
  </Teleport>
</template>
