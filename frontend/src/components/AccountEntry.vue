<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useAuth } from '../composables/useAuth'
import { personalPagePath } from '../lib/personalNavigation'
import AccountAvatar from './AccountAvatar.vue'
import '../styles/components/AccountEntry.css'

// 头像直达设置中的个人资料；访客登录后回到同一位置。
const route = useRoute()
const { user, state } = useAuth()
const signedIn = computed(() => state.value === 'ready' && user.value !== null)
const destination = computed(() => {
  const from = route.name === 'settings' || route.name === 'settings-profile' ? route.query.from : route.fullPath
  const path = personalPagePath(from)
  return state.value === 'ready' && !user.value ? { name: 'auth', query: { redirect: path } } : path
})
</script>

<template>
  <RouterLink class="personal-center-trigger" :to="destination" aria-label="个人资料"
    :aria-busy="state === 'loading'" :aria-current="route.name === 'settings-profile' ? 'page' : undefined">
    <AccountAvatar :account="signedIn ? user : null" image-only />
  </RouterLink>
</template>
