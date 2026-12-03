<script setup lang="ts">
import { useOfflineDownload } from '../composables/useOfflineDownload'

const props = defineProps<{ mapId: string }>()
const { busy, error, notice, download } = useOfflineDownload(() => props.mapId)
</script>

<template>
  <section class="offline-download-panel" aria-label="离线下载" :aria-busy="busy">
    <button type="button" class="button button--secondary" :disabled="busy" @click="download">
      {{ busy ? '正在生成并下载…' : '下载离线地图' }}
    </button>
    <p v-if="error" class="offline-error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
  </section>
</template>

<style scoped src="../styles/components/OfflineDownloadPanel.css"></style>
