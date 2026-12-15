<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import VueDraggableResizable, { type HandleType } from 'vue-draggable-resizable'
import type { MapPin } from '../types/publicMap'
import MapDetailPanel from './MapDetailPanel.vue'

const props = defineProps<{
  id: string
  pin?: MapPin
  number?: number
  editable?: boolean
  title?: string
  editorTitle?: string
  busy?: boolean
  active: boolean
  minimized: boolean
  stackOrder: number
  offset: number
  layout: { width: number; height: number; mapRight: number; mapTop: number; narrow: boolean }
}>()
const emit = defineEmits<{ close: []; editPin: []; activate: []; minimize: [] }>()

type CardRect = { x: number; y: number; width: number; height: number }

const DEFAULT_WIDTH = 440
const DEFAULT_DESKTOP_HEIGHT = 600
const MIN_WIDTH = 256
const MIN_HEIGHT = 120
const desktopHandles: HandleType[] = ['tl', 'tm', 'tr', 'mr', 'br', 'bm', 'bl', 'ml']
const narrowHandles: HandleType[] = ['tm']

const card = ref<HTMLElement | null>(null)
const desktopPosition = shallowRef<Pick<CardRect, 'x' | 'y'>>()
const desktopSize = shallowRef<Pick<CardRect, 'width' | 'height'>>()
const narrowHeight = ref<number>()
const revision = ref(0)

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(value, maximum))
}

function preferenceHeight() {
  if (props.title) return DEFAULT_DESKTOP_HEIGHT
  if (props.pin?.imageUrl) return props.editable ? 450 : 410
  if (props.pin?.description) return props.editable ? 208 : 168
  return MIN_HEIGHT
}

const minWidth = computed(() => Math.min(MIN_WIDTH, props.layout.width))
const minHeight = computed(() => Math.min(props.editorTitle ? 230 : MIN_HEIGHT, props.layout.height))
const rect = computed<CardRect>(() => {
  const { width, height, mapRight, mapTop, narrow } = props.layout
  const preferredHeight = props.editorTitle ? 520 : preferenceHeight()
  if (narrow) {
    const preferred = Math.min(preferredHeight, Math.round(height * (props.editorTitle ? .85 : .65)))
    const cardHeight = clamp(narrowHeight.value ?? preferred, minHeight.value, height)
    return { x: 0, y: height - cardHeight, width, height: cardHeight }
  }

  const cardWidth = clamp(desktopSize.value?.width ?? DEFAULT_WIDTH, minWidth.value, width)
  const desktopHeight = props.editorTitle ? preferredHeight : DEFAULT_DESKTOP_HEIGHT
  const cardHeight = clamp(desktopSize.value?.height ?? desktopHeight, minHeight.value, height)
  return {
    x: clamp(desktopPosition.value?.x ?? mapRight - 16 - cardWidth - props.offset, 0, width - cardWidth),
    y: clamp(desktopPosition.value?.y ?? mapTop + 108 + props.offset, 0, height - cardHeight),
    width: cardWidth,
    height: cardHeight,
  }
})

const cardTitle = computed(() => props.editorTitle || props.title || props.pin?.name)
const closeLabel = computed(() => props.editorTitle ? '取消编辑' : props.title ? `关闭${props.title}` : '关闭地点详情')
const visibleContent = computed(() => props.layout.width && props.layout.height && cardTitle.value)
const shown = computed(() => !props.minimized && (!props.layout.narrow || props.active))

function getBounds() {
  return card.value?.getBoundingClientRect()
}

watch([() => props.layout.width, () => props.layout.height, () => props.layout.narrow], resetFrame)
watch(() => props.editorTitle, async (title) => {
  revision.value++
  if (!title) return
  await nextTick()
  card.value?.querySelector<HTMLInputElement>('#pin-editing-name')?.focus({ preventScroll: true })
}, { immediate: true, flush: 'post' })

function resetFrame() {
  const active = document.activeElement
  const focusedInCard = card.value?.contains(active)
  const focusedId = focusedInCard ? active?.id : ''
  const scrollSelector = props.editorTitle ? '.pin-editing-fields' : '.place-card-body'
  const scrollTop = card.value?.querySelector(scrollSelector)?.scrollTop ?? 0
  revision.value++
  // 重建外框以刷新组件内部边界，编辑内容由页面持有。
  void nextTick(() => {
    const scroller = card.value?.querySelector(scrollSelector)
    if (scroller) scroller.scrollTop = scrollTop
    if (!focusedInCard) return
    const field = focusedId ? document.getElementById(focusedId) : null
    if (field && card.value?.contains(field)) field.focus({ preventScroll: true })
    else card.value?.focus({ preventScroll: true })
  })
}

function rememberPosition(x: number, y: number) {
  desktopPosition.value = { x, y }
}

function rememberSize(x: number, y: number, width: number, height: number) {
  if (props.layout.narrow) narrowHeight.value = height
  else {
    desktopPosition.value = { x, y }
    desktopSize.value = { width, height }
  }
}

function restoreDefault() {
  desktopPosition.value = undefined
  desktopSize.value = undefined
  narrowHeight.value = undefined
  resetFrame()
}

// 焦点在卡片上时，方向键移动，Shift + 方向键调整大小。
function moveWithKeyboard(event: KeyboardEvent) {
  if (!(event.target instanceof HTMLElement) || !event.target.matches('.place-card')) return
  const dx = event.key === 'ArrowLeft' ? -16 : event.key === 'ArrowRight' ? 16 : 0
  const dy = event.key === 'ArrowUp' ? -16 : event.key === 'ArrowDown' ? 16 : 0
  const { narrow, width: areaWidth, height: areaHeight } = props.layout
  if (!(dx || dy) || (narrow && (!event.shiftKey || !dy))) return
  event.preventDefault()
  const { x, y, width, height } = rect.value
  if (event.shiftKey) {
    const nextHeight = narrow ? height - dy : height + dy
    rememberSize(x, y,
      clamp(width + dx, minWidth.value, areaWidth - x),
      clamp(nextHeight, minHeight.value, narrow ? areaHeight : areaHeight - y))
  } else {
    rememberPosition(clamp(x + dx, 0, areaWidth - width), clamp(y + dy, 0, areaHeight - height))
  }
  resetFrame()
}
</script>

<template>
  <!-- 收起时保留原浮窗和编辑表单，每个图钉各自记住尺寸。 -->
  <VueDraggableResizable v-if="visibleContent" v-show="shown" :key="revision"
    class-name="floating-pin-window" class-name-handle="floating-pin-handle"
    :x="rect.x" :y="rect.y" :w="rect.width" :h="rect.height" :z="stackOrder"
    :min-width="minWidth" :min-height="minHeight"
    :draggable="!layout.narrow" :handles="layout.narrow ? narrowHandles : desktopHandles"
    active parent prevent-deactivation drag-handle=".place-card-heading" drag-cancel="button"
    @drag-stop="rememberPosition" @resize-stop="rememberSize" @pointerdown="emit('activate')"
    @focusin="emit('activate')" @keydown="moveWithKeyboard" @touchcancel="resetFrame">
    <section :id="`pin-window-${id}`" ref="card" class="place-card" tabindex="-1"
      :aria-labelledby="`place-heading-${id}`" :aria-busy="busy || undefined" @keydown.esc.stop.prevent="emit('close')">
      <header class="place-card-heading" :class="{ 'place-card-heading--unnumbered': !number }">
        <span v-if="number" class="place-number" aria-hidden="true">{{ number }}</span>
        <h2 :id="`place-heading-${id}`">{{ cardTitle }}</h2>
        <div class="place-card-controls">
          <button type="button" class="icon-button" aria-label="恢复默认位置和大小" title="恢复默认位置和大小"
            @click="restoreDefault">
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 11a8 8 0 1 1 2.3 6.7M4 5v6h6" /></svg>
          </button>
          <button type="button" class="icon-button" aria-label="最小化浮窗" title="最小化浮窗" @click="emit('minimize')">
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 16h12" /></svg>
          </button>
          <button type="button" class="icon-button" :aria-label="closeLabel"
            :disabled="busy" @click="emit('close')">
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
          </button>
        </div>
      </header>
      <slot v-if="editorTitle" name="editor" />
      <slot v-else-if="title" :getBounds="getBounds" />
      <MapDetailPanel v-else-if="pin" :pin="pin" :editable="!!editable" @edit-pin="emit('editPin')" />
    </section>
  </VueDraggableResizable>
</template>
