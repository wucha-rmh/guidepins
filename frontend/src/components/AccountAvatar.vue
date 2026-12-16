<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AccountIdentity } from '../types/auth'
import '../styles/components/AccountAvatar.css'

// 入口与个人页面共用头像显示和失败回退，文件读取始终按当前会话鉴权。
const props = defineProps<{ account: Pick<AccountIdentity, 'id' | 'email' | 'avatarPath'> | null; imageOnly?: boolean }>()
const failed = ref(false)
const src = computed(() => props.account?.avatarPath
  ? `/api/auth/avatar?v=${encodeURIComponent(props.account.avatarPath)}&account=${encodeURIComponent(props.account.id)}` : '')
watch(src, () => { failed.value = false })
</script>

<template>
  <span class="account-avatar" aria-hidden="true">
    <img v-if="src && !failed" :key="src" :src="src" alt="" @error="failed = true" />
    <span v-else-if="!imageOnly && account?.email">{{ account.email.charAt(0).toUpperCase() }}</span>
    <svg v-else viewBox="0 0 24 24" fill="none" focusable="false"><circle cx="12" cy="8" r="3.5" /><path d="M5 20v-2a7 7 0 0 1 14 0v2" /></svg>
  </span>
</template>
