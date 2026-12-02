<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useAuth } from '../composables/useAuth'
import { personalPagePath } from '../lib/personalNavigation'
import AccountAvatar from './AccountAvatar.vue'
import '../styles/components/AccountEntry.css'

// 全站只保留个人主页入口；账号资料、头像编辑和退出由个人页面承接。
const route = useRoute()
const { user, state } = useAuth()
const signedIn = computed(() => state.value === 'ready' && user.value !== null)
const destination = computed(() => {
  const path = route.name === 'personal-home' ? route.fullPath : personalPagePath(route.fullPath)
  return state.value === 'ready' && !user.value ? { name: 'auth', query: { redirect: path } } : path
})
</script>

<template>
  <RouterLink class="personal-center-trigger" :class="{ 'personal-center-trigger--signed-in': signedIn }"
    :to="destination" aria-label="个人主页" title="个人主页" :aria-busy="state === 'loading'"
    :aria-current="route.name === 'personal-home' ? 'page' : undefined">
    <AccountAvatar :account="signedIn ? user : null" />
  </RouterLink>
</template>
