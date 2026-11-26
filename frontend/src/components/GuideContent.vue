<script setup lang="ts">
import type { GuideDetail } from '../types/guideEditing'
import type { MapPin } from '../types/publicMap'

// 攻略只读内容供管理侧栏与单地点卡片共用，数据读取和写入仍由攻略模块负责。
defineProps<{ guide: GuideDetail; pins: MapPin[] }>()
defineEmits<{ focusPin: [pinId: string] }>()
</script>

<template>
  <div class="guide-content">
    <p class="guide-body-text">{{ guide.body }}</p>
    <p v-if="guide.sourceUrl" class="guide-source">
      <a class="text-link" :href="guide.sourceUrl" target="_blank" rel="noopener noreferrer">查看原始出处 ↗</a>
    </p>
    <p v-if="guide.pins.length" class="guide-pins">
      <span class="guide-pins-label">沿途：</span>
      <button v-for="link in [...guide.pins].sort((a, b) => a.position - b.position)" :key="link.pinId"
        type="button" class="text-link guide-pin-link" @click="$emit('focusPin', link.pinId)">
        {{ pins.find(pin => pin.id === link.pinId)?.name ?? '已删除的地点' }}
      </button>
    </p>
  </div>
</template>
