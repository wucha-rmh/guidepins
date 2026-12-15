<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { ManagedMap } from '../../types/mapManagement'
import type { MapPin } from '../../types/publicMap'
import GuideImportConfirmation from './GuideImportConfirmation.vue'
import GuideImportProgress from './GuideImportProgress.vue'
import { isActiveGuideImport, type GuideCandidate, type GuideImportConfirmationInput, type GuideImportInput,
  type GuideImportMapDraft, type GuideImportTask, type GuidePinDraft } from './types'

const props = defineProps<{
  task?: GuideImportTask
  busy: boolean
  stopping: boolean
  error: string
  confirmError: string
  canResume: boolean
  drafts: GuidePinDraft[]
  mapDraft?: GuideImportMapDraft
  cityTask: boolean
  createdMap?: ManagedMap
  pins: MapPin[]
  saving: boolean
  savedCount: number
  pickingPlace: string
}>()
const emit = defineEmits<{
  submit: [input: GuideImportInput]; resume: []; stop: []
  candidate: [draft: GuidePinDraft, candidate: GuideCandidate]
  pick: [draft: GuidePinDraft]
  confirm: [input: GuideImportConfirmationInput]
}>()

const linkInput = ref<HTMLInputElement | null>(null)
const guideUrl = defineModel<string>('guideUrl', { required: true })
const guideText = defineModel<string>('guideText', { required: true })
const showText = defineModel<boolean>('showText', { required: true })
const editing = defineModel<boolean>('editing', { required: true })
const inputError = ref('')
const result = computed(() => props.task?.status === 'completed' ? props.task.preview : undefined)
const failure = computed(() => props.task?.status === 'failed' ? props.task.error : undefined)
const waiting = computed(() => props.busy || isActiveGuideImport(props.task))
const wantsText = new Set(['GUIDE_LOGIN_REQUIRED', 'GUIDE_ACCESS_DENIED', 'GUIDE_SOURCE_UNSUPPORTED',
  'UNSUPPORTED_GUIDE_URL', 'GUIDE_TEXT_UNAVAILABLE', 'GUIDE_FETCH_FAILED', 'GUIDE_TOO_LARGE'])
function submit() {
  inputError.value = ''
  const link = guideUrl.value.trim()
  const text = showText.value ? guideText.value.trim() : ''
  if (!link && !text) {
    inputError.value = '请填写攻略链接或粘贴正文。'
    return
  }
  if (link) {
    try {
      const url = new URL(link)
      if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) throw new Error()
    } catch {
      inputError.value = '请填写有效的 HTTPS 攻略链接。'
      return
    }
  }
  editing.value = false
  emit('submit', link ? { guideUrl: link, guideText: text || undefined } : { guideText: text })
}

async function editLink() {
  editing.value = true
  await nextTick()
  linkInput.value?.focus()
}

watch(failure, value => {
  if (value && wantsText.has(value.code)) showText.value = true
}, { immediate: true })
</script>

<template>
  <div class="place-card-body guide-import-content">
    <form v-if="editing || (!result && !savedCount)" class="stack-form" @submit.prevent="submit">
      <label class="form-field">
        攻略链接
        <input id="guide-import-url" ref="linkInput" v-model="guideUrl" type="url" maxlength="2083"
          autocomplete="off" :disabled="waiting" placeholder="https://…" />
        <span class="form-help">支持小红书、去哪儿旅行者游记，也可直接粘贴正文。</span>
      </label>
      <label v-if="showText" class="form-field">
        攻略正文
        <textarea id="guide-import-text" v-model="guideText" rows="5" maxlength="20000" :disabled="waiting"
          placeholder="可粘贴标题和正文" />
      </label>
      <div class="guide-import-actions">
        <button class="button button--primary" type="submit" :disabled="waiting">分析攻略</button>
        <button v-if="!showText" class="text-link" type="button" :disabled="waiting"
          @click="showText = true">粘贴正文</button>
        <button v-if="result || savedCount" class="text-link" type="button" @click="editing = false">{{
          savedCount ? '返回导入结果' : '返回预览'
        }}</button>
      </div>
    </form>
    <GuideImportProgress v-if="waiting || task?.status === 'cancelled'" :task="task"
      :busy="busy" :stopping="stopping" :paused="canResume" />
    <p v-if="inputError || error || failure" class="form-error" role="alert">{{ inputError || error || failure?.message }}</p>
    <div v-if="canResume || task?.status === 'queued' || task?.status === 'running'" class="guide-import-actions">
      <button v-if="canResume" class="button button--secondary" type="button" @click="$emit('resume')">继续查看进度</button>
      <button v-if="task?.status === 'queued' || task?.status === 'running'" class="button button--secondary"
        type="button" :disabled="stopping" @click="$emit('stop')">停止分析</button>
    </div>
    <template v-if="!editing && (result || savedCount)">
      <p class="guide-import-progress" role="status">
        <template v-if="createdMap">已创建「{{ createdMap.name }}」，保存了 {{ savedCount }} 个图钉</template>
        <template v-else-if="savedCount">已导入 {{ savedCount }} 个图钉</template>
        <template v-else-if="result">
          {{ result.status === 'partial' ? '已返回部分结果' : '分析完成' }} · {{ result.places.length }} 处地点
          <span v-if="result.warning"> · {{ result.warning }}</span>
        </template>
      </p>
      <p v-if="result?.places.length === 0">这篇攻略里没有找到适合当前城市的地点。</p>
      <RouterLink v-if="createdMap" class="text-link"
        :to="{ name: 'public-map', params: { cityId: createdMap.cityId, mapId: createdMap.id }, query: { tab: 'mine' } }">打开新地图</RouterLink>
      <GuideImportConfirmation v-if="!savedCount && mapDraft" :drafts="drafts" :pins="pins" :saving="saving"
        :map-draft="mapDraft" :city-task="cityTask" :picking-place="pickingPlace" :error="confirmError"
        @candidate="(draft, candidate) => emit('candidate', draft, candidate)" @pick="emit('pick', $event)"
        @confirm="emit('confirm', $event)" />
      <button class="text-link" type="button" :disabled="saving || !!pickingPlace" @click="editLink">分析其他攻略</button>
    </template>
  </div>
</template>

<style scoped>
.guide-import-content { gap: 14px; align-content: start; }
.guide-import-content p { margin: 0; overflow-wrap: anywhere; }
.guide-import-content textarea {
  width: 100%;
  min-width: 0;
  padding: 10px;
  resize: vertical;
  font: inherit;
  color: var(--text);
  background: var(--paper);
  border: 1px solid var(--control-line);
  border-radius: 8px;
}
.guide-import-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.guide-import-progress { color: var(--text-secondary); font-size: .875rem; }
textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
