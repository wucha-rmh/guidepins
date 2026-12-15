<script setup lang="ts">
import { onMounted, onScopeDispose, ref } from 'vue'
import '../styles/components/MapPinMenu.css'

defineProps<{ count?: number; canAdd?: boolean; canImport?: boolean; busy?: boolean }>()
const emit = defineEmits<{ add: []; importGuide: []; fit: [view: 'urban' | 'city'] }>()
const open = ref(false)
const menu = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)

function outside(event: PointerEvent) {
  if (event.target instanceof Node && !menu.value?.contains(event.target)) open.value = false
}

function leave(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && !menu.value?.contains(event.relatedTarget)) open.value = false
}

function escape(event: KeyboardEvent) {
  if (!open.value) return
  // 先关闭菜单，避免同一个 Esc 同时关闭浮窗或取消放置。
  event.stopPropagation()
  event.preventDefault()
  closeAndFocus()
}

function closeAndFocus() {
  open.value = false
  trigger.value?.focus({ preventScroll: true })
}

function fit(view: 'urban' | 'city') {
  closeAndFocus()
  emit('fit', view)
}

function add() {
  open.value = false
  emit('add')
}

function importGuide() {
  open.value = false
  emit('importGuide')
}

onMounted(() => document.addEventListener('pointerdown', outside))
onScopeDispose(() => document.removeEventListener('pointerdown', outside))
</script>

<template>
  <div ref="menu" class="map-pin-menu" @focusout="leave" @keydown.esc="escape">
    <button ref="trigger" type="button" class="button button--secondary map-pin-menu-trigger"
      title="更多地图操作" aria-label="更多地图操作" :aria-expanded="open"
      aria-controls="map-pin-menu-panel" @click="open = !open">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="5" cy="12" r="1.6" /><circle cx="12" cy="12" r="1.6" /><circle cx="19" cy="12" r="1.6" />
      </svg>
    </button>
    <div id="map-pin-menu-panel" v-show="open" class="map-pin-menu-panel">
      <button type="button" class="button button--secondary map-pin-menu-item" @click="fit('urban')">主城区</button>
      <button type="button" class="button button--secondary map-pin-menu-item" @click="fit('city')">查看全市</button>
      <div v-if="count !== undefined" class="map-pin-menu-pin-tools">
        <p class="map-pin-count">{{ count }} 处地点</p>
        <button v-if="canAdd" type="button" class="button button--secondary map-pin-menu-item" :disabled="busy" @click="add">
          <span aria-hidden="true">＋</span> 新增图钉
        </button>
        <button v-if="canImport" type="button" class="button button--secondary map-pin-menu-item" @click="importGuide">
          从攻略导入
        </button>
      </div>
    </div>
  </div>
</template>
