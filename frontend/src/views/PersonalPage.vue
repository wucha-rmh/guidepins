<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AvatarEditor from '../components/AvatarEditor.vue'
import StatePanel from '../components/StatePanel.vue'
import { useAuth } from '../composables/useAuth'
import { mapReturnPath } from '../lib/personalNavigation'
import './PersonalPage.css'

// 页面负责个人导航和账号区域的组合；认证与头像读写继续由原有模块负责。
const route = useRoute()
const router = useRouter()
const { user, state, busy, error, restore, logout } = useAuth()
const signingOut = ref(false)
const logoutFailed = ref(false)
let active = true
const returnMap = computed(() => mapReturnPath(route.query.from))
const returnTo = computed(() => returnMap.value ?? '/')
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
  <div class="personal-page">
    <header class="personal-page-heading">
      <h1>个人主页</h1>
      <RouterLink class="back-link" :to="returnTo"><span aria-hidden="true">←</span>{{ returnMap ? '返回地图' : '返回城市目录' }}</RouterLink>
    </header>
    <div v-if="state === 'ready' && user" class="personal-workspace">
      <aside class="personal-sidebar">
        <nav aria-label="个人导航">
          <RouterLink class="personal-nav-item" :to="{ name: 'personal-home', query: route.query }" aria-current="page">
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="8" r="3.5" /><path d="M5 20v-2a7 7 0 0 1 14 0v2" /></svg>
            个人资料
          </RouterLink>
          <RouterLink class="personal-nav-item" :to="mapsTo">
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3V6Zm6-3v15m6-12v15" /></svg>
            我的地图
          </RouterLink>
        </nav>
        <div class="personal-session">
          <button type="button" :disabled="busy" @click="exit">退出登录</button>
        </div>
      </aside>
      <section class="personal-content" aria-labelledby="personal-profile-heading">
        <header class="personal-section-heading">
          <h2 id="personal-profile-heading">个人资料</h2>
          <p>管理当前账号与头像</p>
        </header>
        <dl class="personal-account-details">
          <div><dt>{{ user.email ? '邮箱' : '手机号' }}</dt><dd class="personal-account-identity">{{ identity }}</dd></div>
          <div><dt>账号角色</dt><dd>{{ user.role === 'admin' ? '管理员' : '普通用户' }}</dd></div>
        </dl>
        <section class="personal-avatar-section" aria-labelledby="personal-avatar-heading">
          <h3 id="personal-avatar-heading">头像</h3>
          <AvatarEditor :key="user.id" />
        </section>
      </section>
    </div>
    <section v-else class="personal-page-state" aria-label="个人主页登录状态">
      <StatePanel v-if="state === 'error'" kind="error" title="无法确认登录状态" :description="error"
        retry-label="重新检查登录状态" @retry="restore">
        <button v-if="logoutFailed" type="button" class="button button--secondary" :disabled="busy" @click="exit">重试退出</button>
      </StatePanel>
      <StatePanel v-else kind="loading" :title="signingOut ? '正在退出登录' : '正在确认登录状态'"
        description="请稍候。" />
    </section>
  </div>
</template>
