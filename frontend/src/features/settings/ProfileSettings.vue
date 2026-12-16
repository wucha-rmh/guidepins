<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AvatarEditor from '../../components/AvatarEditor.vue'
import StatePanel from '../../components/StatePanel.vue'
import { useAuth } from '../../composables/useAuth'
import { mapReturnPath } from '../../lib/personalNavigation'
import './ProfileSettings.css'

// 个人资料嵌入设置，认证和头像读写继续复用原有模块。
const route = useRoute()
const router = useRouter()
const { user, state, busy, error, restore, logout } = useAuth()
const signingOut = ref(false)
const logoutFailed = ref(false)
let active = true
const returnMap = computed(() => mapReturnPath(route.query.from))
const sourceCity = computed(() => returnMap.value ? String(router.resolve(returnMap.value).params.cityId ?? '') : '')
const mapsTo = computed(() => sourceCity.value
  ? { name: 'city-map', params: { cityId: sourceCity.value }, query: { tab: 'mine' } }
  : { name: 'cities', query: { tab: 'mine' } })
const identity = computed(() => user.value?.email || user.value?.phone || '')

// 先等会话恢复完成；会话失效立即移除账号区域，再带当前页面地址转登录。
watch([state, user], () => {
  if (state.value === 'ready' && !user.value && !signingOut.value) {
    void router.replace({ name: 'auth', query: { redirect: route.fullPath } })
  }
}, { immediate: true })

async function exit() {
  if (busy.value) return
  signingOut.value = true
  logoutFailed.value = false
  try {
    await logout()
    if (active) await router.replace({ name: 'cities' })
  } catch {
    // 退出结果未知时展示既有错误和重试入口，不把失败当作退出成功。
    logoutFailed.value = true
  } finally { signingOut.value = false }
}
onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="settings-content" aria-labelledby="personal-profile-heading">
    <header class="settings-section-heading">
      <h2 id="personal-profile-heading">个人资料</h2>
    </header>
    <div v-if="state === 'ready' && user" class="settings-card profile-settings-card">
      <dl class="profile-account-details">
        <div><dt>{{ user.email ? '邮箱' : '手机号' }}</dt><dd>{{ identity }}</dd></div>
        <div><dt>账号角色</dt><dd>{{ user.role === 'admin' ? '管理员' : '普通用户' }}</dd></div>
      </dl>
      <section class="profile-avatar-section" aria-labelledby="profile-avatar-heading">
        <h3 id="profile-avatar-heading">头像</h3>
        <AvatarEditor :key="user.id" />
      </section>
      <div class="profile-actions">
        <RouterLink class="button button--secondary" :to="mapsTo">我的地图</RouterLink>
        <button class="button button--secondary" type="button" :disabled="busy" @click="exit">退出登录</button>
      </div>
    </div>
    <div v-else class="settings-card profile-settings-card">
      <StatePanel v-if="state === 'error'" kind="error" title="无法确认登录状态" :description="error"
        retry-label="重新检查登录状态" @retry="restore">
        <button v-if="logoutFailed" type="button" class="button button--secondary" :disabled="busy" @click="exit">重试退出</button>
      </StatePanel>
      <StatePanel v-else kind="loading" :title="signingOut ? '正在退出登录' : '正在确认登录状态'"
        description="请稍候。" />
    </div>
  </section>
</template>
