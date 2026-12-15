<script setup lang="ts">
import { computed } from 'vue'
import { isActiveGuideImport, type GuideImportTask } from './types'

const props = defineProps<{ task?: GuideImportTask; busy: boolean; stopping: boolean; paused: boolean }>()

const labels: Record<GuideImportTask['status'], string> = {
  queued: '等待分析',
  running: '正在分析攻略并搜索地点',
  cancelling: '正在停止分析',
  cancelled: '分析已停止',
  completed: '攻略预览已就绪',
  failed: '攻略分析失败',
}
const message = computed(() => {
  if (props.stopping && isActiveGuideImport(props.task)) return labels.cancelling
  if (props.paused) return '暂时无法查看进度'
  if (props.task) return labels[props.task.status]
  return props.busy ? '正在提交攻略' : ''
})
</script>

<template>
  <div v-if="message" class="guide-progress">
    <span role="status">{{ message }}</span>
    <progress v-if="busy && (!task || isActiveGuideImport(task))" :aria-label="message" />
  </div>
</template>

<style scoped>
.guide-progress { display: grid; gap: 5px; color: var(--text-secondary); font-size: .875rem; }
.guide-progress progress { width: 100%; height: .55rem; accent-color: var(--accent); }
</style>
