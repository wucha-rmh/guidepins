<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { MetroDisplayOptions, MetroLine } from '../lib/basemap/metro'
import '../styles/components/MapDisplayControl.css'

// 只负责面板和键盘交互；显示偏好及真实图层更新交给调用方。
const props = defineProps<{ modelValue: MetroDisplayOptions; lines: readonly MetroLine[]; disabled: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: MetroDisplayOptions] }>()
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const open = ref(false)
const anyLineVisible = computed(() => props.modelValue.enabled &&
  props.lines.some(line => !props.modelValue.hiddenLineRefs.includes(line.ref)))

function close(focus = false) {
  open.value = false
  if (focus) trigger.value?.focus({ preventScroll: true })
}
async function toggle() {
  if (open.value) { close(); return }
  open.value = true
  await nextTick()
  panel.value?.querySelector('button')?.focus({ preventScroll: true })
}
function toggleMetro() {
  // 总开关关闭后保留选线；所有线路均单独关闭时，再开启总开关恢复全部。
  emit('update:modelValue', {
    enabled: !anyLineVisible.value,
    hiddenLineRefs: !anyLineVisible.value && props.lines.every(line => props.modelValue.hiddenLineRefs.includes(line.ref))
      ? [] : props.modelValue.hiddenLineRefs,
  })
}
function toggleLine(ref: string) {
  const hidden = props.modelValue.hiddenLineRefs
  emit('update:modelValue', { enabled: true,
    hiddenLineRefs: hidden.includes(ref) ? hidden.filter(item => item !== ref) : [...hidden, ref] })
}
function keepFocus(event: PointerEvent) {
  // 面板留白不夺走按钮焦点，避免 focusout 先销毁面板而吞掉点击。
  if (event.target instanceof Element && !event.target.closest('button')) event.preventDefault()
}
function outside(event: Event) {
  if (open.value && event.target instanceof Node && !root.value?.contains(event.target)) close()
}
function leave(event: FocusEvent) {
  // Tab 到浏览器界面时没有新的 document focusin，也应收起面板。
  if (!(event.relatedTarget instanceof Node) || !root.value?.contains(event.relatedTarget)) close()
}
watch(() => props.disabled, (disabled) => { if (disabled) close() })
onMounted(() => {
  document.addEventListener('pointerdown', outside)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside)
})
</script>

<template>
  <div ref="root" class="map-display-control" @pointerdown.stop="keepFocus" @click.stop @dblclick.stop @wheel.stop
    @focusout="leave" @keydown.esc.stop.prevent="close(true)">
    <button ref="trigger" type="button" class="map-display-trigger" :disabled="disabled"
      :aria-expanded="open" aria-controls="map-display-panel" @click="toggle">
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5" /></svg>
      显示元素
    </button>
    <div v-if="open" id="map-display-panel" ref="panel" class="map-display-panel" role="group" aria-label="地图显示元素">
      <button type="button" class="map-display-option map-display-master" :aria-pressed="anyLineVisible"
        @click="toggleMetro">地铁</button>
      <div class="map-display-lines" role="group" aria-label="选择地铁线路">
        <button v-for="line in lines" :key="line.ref" type="button" class="map-display-option map-display-line"
          :style="{ '--metro-line-color': line.colour }" :disabled="!modelValue.enabled"
          :aria-pressed="modelValue.enabled && !modelValue.hiddenLineRefs.includes(line.ref)"
          @click="toggleLine(line.ref)">{{ line.ref }}号线</button>
      </div>
    </div>
  </div>
</template>
