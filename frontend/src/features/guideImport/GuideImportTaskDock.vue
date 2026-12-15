<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import GuideImportProgress from './GuideImportProgress.vue'
import { useGuideImportTasks } from './useGuideImport'
import { isActiveGuideImport } from './types'

const route = useRoute()
const router = useRouter()
const tasks = useGuideImportTasks()
const entries = computed(() => [...tasks.entries.values()].reverse().filter(entry => entry.key !== tasks.visibleTarget.value))
type TaskEntry = (typeof entries.value)[number]
const onMapPage = computed(() => route.name === 'city-map' || route.name === 'public-map')
const navigationError = ref('')
watch(() => route.fullPath, () => { navigationError.value = '' })

function onTaskPage(entry: TaskEntry) {
  return route.params.cityId === entry.cityId && (route.params.mapId ?? null) === entry.mapId
}

async function openPreview(entry: TaskEntry) {
  navigationError.value = ''
  try {
    const newMap = entry.saved?.map
    if (newMap) {
      await router.push({ name: 'public-map', params: { cityId: newMap.cityId, mapId: newMap.id }, query: { tab: 'mine' } })
      return
    }
    if (!onTaskPage(entry)) {
      await router.push(entry.mapId ? { name: 'public-map', params: { cityId: entry.cityId, mapId: entry.mapId } }
        : { name: 'city-map', params: { cityId: entry.cityId }, query: { tab: 'mine' } })
    }
    if (onTaskPage(entry) && tasks.entries.get(entry.key) === entry) tasks.openedTarget.value = entry.key
  } catch {
    navigationError.value = '无法打开攻略所在地图，请稍后重试。'
  }
}
</script>

<template>
  <aside v-if="entries.length" class="guide-task-dock" :class="{ 'guide-task-dock--on-map': onMapPage }"
    aria-label="攻略分析任务">
    <p v-if="navigationError" class="form-error" role="alert">{{ navigationError }}</p>
    <ul>
      <li v-for="entry in entries" :key="entry.key" class="guide-task">
        <strong class="guide-task-name">{{ entry.name }}</strong>
        <p v-if="entry.confirming" role="status">正在导入图钉…</p>
        <p v-else-if="entry.saved?.map" role="status">已创建「{{ entry.saved.map.name }}」</p>
        <p v-else-if="entry.saved" role="status">已导入 {{ entry.saved.pins.length }} 个图钉</p>
        <GuideImportProgress v-else :task="entry.task" :busy="entry.busy" :stopping="entry.stopping"
          :paused="!!entry.error && isActiveGuideImport(entry.task)" />
        <p v-if="entry.error || entry.stopError || entry.confirmError || entry.task?.status === 'failed'" class="form-error" role="alert">
          {{ entry.stopError || entry.confirmError || entry.error || (entry.task?.status === 'failed' ? entry.task.error.message : '') }}
        </p>
        <div class="guide-task-actions">
          <button v-if="entry.saved || entry.task?.status === 'completed' || onTaskPage(entry)"
            class="text-link" type="button" @click="openPreview(entry)">
            {{ entry.saved?.map ? '打开新地图' : entry.saved ? '查看导入结果' : entry.task?.status === 'completed' ? '查看预览' : '展开' }}
          </button>
          <button v-if="entry.error && !entry.busy && isActiveGuideImport(entry.task)" class="text-link"
            type="button" @click="tasks.resume(entry)">继续查看进度</button>
          <button v-if="entry.task?.status === 'queued' || entry.task?.status === 'running'" class="text-link"
            type="button" :disabled="entry.stopping" @click="tasks.stop(entry)">停止分析</button>
          <button v-if="!entry.confirming && (entry.task || !entry.busy) && !isActiveGuideImport(entry.task)" class="text-link"
            type="button" @click="tasks.dismiss(entry)">关闭</button>
        </div>
      </li>
    </ul>
  </aside>
</template>

<style scoped>
.guide-task-dock {
  --guide-dock-right: 16px;
  position: fixed;
  z-index: 31;
  inset: auto var(--guide-dock-right) max(16px, env(safe-area-inset-bottom)) auto;
  width: min(280px, calc(100% - 16px - var(--guide-dock-right)));
  max-height: min(40vh, 320px);
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--paper);
  color: var(--text);
  box-shadow: 0 8px 26px #263d2f24;
}
/* 任务条保持在桌面浮窗上方，并为地图右侧的恢复按钮留出位置。 */
.guide-task-dock--on-map {
  --guide-dock-right: calc(var(--map-controls-right) + var(--map-display-trigger-width) + 8px);
}
.guide-task-dock ul { padding: 0; margin: 0; list-style: none; }
.guide-task { display: grid; gap: 6px; padding: 11px 14px; }
.guide-task + .guide-task { border-top: 1px solid var(--line); }
.guide-task-name { overflow-wrap: anywhere; font-size: .9rem; }
.guide-task p { margin: 0; }
.guide-task .form-error { margin: 0; }
.guide-task-dock > .form-error { margin: 8px 14px; }
.guide-task-actions { display: flex; flex-wrap: wrap; column-gap: 12px; }
</style>
