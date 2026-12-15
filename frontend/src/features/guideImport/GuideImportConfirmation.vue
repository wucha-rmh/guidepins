<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { LngLat } from 'maplibre-gl'
import { errorMessage } from '../../api/client'
import { validateMapName } from '../../api/mapManagement'
import { validatePinDescription, validatePinName } from '../../api/pinEditing'
import type { MapPin } from '../../types/publicMap'
import type { GuideCandidate, GuideImportConfirmationInput, GuideImportMapDraft, GuidePinDraft, GuidePlace } from './types'

const props = defineProps<{
  drafts: GuidePinDraft[]
  pins: MapPin[]
  mapDraft: GuideImportMapDraft
  cityTask: boolean
  saving: boolean
  pickingPlace: string
  error: string
}>()
const emit = defineEmits<{
  candidate: [draft: GuidePinDraft, candidate: GuideCandidate]
  pick: [draft: GuidePinDraft]
  confirm: [input: GuideImportConfirmationInput]
}>()

const matchLabels: Record<GuidePlace['status'], string> = {
  matched: '已匹配', needs_confirmation: '待确认', unresolved: '未匹配',
}
const searchNotes: Partial<Record<GuidePlace['searchStatus'], string>> = {
  empty: '没有搜索到对应地点', error: '地点查询失败',
  not_searched: '尚未搜索这个地点', budget_exhausted: '本次搜索额度已用完',
}
const DUPLICATE_DISTANCE_METERS = 100
const inputError = ref('')
const mapNameInput = ref<HTMLInputElement | null>(null)
const creatingMap = computed(() => props.cityTask || props.mapDraft.enabled)
const selected = computed(() => props.drafts.filter(draft => draft.selected))
const missingLocation = computed(() => selected.value.some(draft => !draft.location))
const blankName = computed(() => selected.value.some(draft => !draft.name.trim()))
const submitLabel = computed(() => {
  if (props.saving) return creatingMap.value ? '正在创建地图…' : '正在导入图钉…'
  return creatingMap.value ? `创建地图并保存 ${selected.value.length} 个图钉` : `确认导入 ${selected.value.length} 个图钉`
})

function comparableName(name: string) {
  return name.normalize('NFKC').trim().toLowerCase()
}

const duplicates = computed(() => {
  if (creatingMap.value) return new Set<string>()
  const existing = props.pins.map(pin => ({ ...pin, normalizedName: comparableName(pin.name) }))
  return new Set(props.drafts.filter(draft => {
    const coordinates = draft.location?.coordinates
    if (!coordinates) return false
    const point = new LngLat(coordinates.longitude, coordinates.latitude)
    const name = comparableName(draft.name)
    // 同名且临近才提示，由用户决定是否保存。
    return existing.some(pin => pin.normalizedName === name &&
      point.distanceTo(new LngLat(pin.longitude, pin.latitude)) <= DUPLICATE_DISTANCE_METERS)
  }).map(draft => draft.place.name))
})

async function chooseNewMap(enabled: boolean) {
  props.mapDraft.enabled = enabled
  inputError.value = ''
  if (!enabled) return
  await nextTick()
  mapNameInput.value?.focus()
}

function submit() {
  if (props.saving || props.pickingPlace || !selected.value.length || missingLocation.value || blankName.value) return
  inputError.value = ''
  try {
    const places = selected.value.flatMap(draft => {
      const location = draft.location
      if (!location) return []
      return [{
        placeName: draft.place.name,
        name: validatePinName(draft.name),
        description: validatePinDescription(draft.description),
        ...(location.candidateRef ? { candidateRef: location.candidateRef } : { manualCoordinates: location.coordinates }),
      }]
    })
    const mapName = creatingMap.value ? validateMapName(props.mapDraft.name) : undefined
    emit('confirm', { places, mapName })
  } catch (cause) {
    inputError.value = errorMessage(cause)
  }
}
</script>

<template>
  <form v-if="drafts.length" class="guide-confirmation" @submit.prevent="submit">
    <section v-for="(draft, index) in drafts" :key="draft.place.name" class="guide-import-place">
      <div class="guide-import-place-title">
        <h3>{{ draft.place.name }}</h3>
        <span class="guide-import-match" :data-status="draft.place.status">{{ matchLabels[draft.place.status] }}</span>
      </div>
      <p v-if="draft.place.description">{{ draft.place.description }}</p>
      <dl class="guide-import-evidence">
        <dt>原文</dt><dd>{{ draft.place.evidence }}</dd>
        <dt>匹配理由</dt><dd>{{ draft.place.reason }}</dd>
      </dl>
      <p v-if="searchNotes[draft.place.searchStatus]" class="form-help">{{ searchNotes[draft.place.searchStatus] }}</p>
      <ul v-if="draft.place.candidates.length" class="guide-import-candidates" :aria-label="`${draft.place.name}候选地点`">
        <li v-for="candidate in draft.place.candidates" :key="candidate.ref">
          <button type="button" class="guide-import-candidate" :disabled="saving || !candidate.coordinates"
            :aria-pressed="candidate.coordinates ? draft.location?.candidateRef === candidate.ref : undefined"
            @click="emit('candidate', draft, candidate)">
            <span class="guide-import-candidate-name">{{ candidate.name }}</span>
            <span v-if="candidate.ref === draft.place.recommendedRef" class="guide-import-recommended">推荐</span>
            <span v-if="!candidate.coordinates" class="guide-import-address">暂无可用坐标</span>
            <span v-else-if="candidate.district || candidate.address" class="guide-import-address">
              {{ [candidate.district, candidate.address].filter(Boolean).join(' · ') }}
            </span>
          </button>
        </li>
      </ul>
      <div class="guide-confirm-actions">
        <label class="guide-confirm-selection">
          <input v-model="draft.selected" type="checkbox" :disabled="saving" :aria-label="`导入 ${draft.place.name}`" />
          导入此地点
        </label>
        <button class="text-link" type="button" :disabled="saving" :aria-pressed="pickingPlace === draft.place.name"
          :aria-label="`在地图上为 ${draft.place.name} 选点`" @click="emit('pick', draft)">{{
            pickingPlace === draft.place.name ? '取消地图选点' : '在地图上选点'
          }}</button>
      </div>
      <p v-if="draft.location && !draft.location.candidateRef" class="form-help">
        手动坐标 {{ draft.location.coordinates.longitude.toFixed(6) }}, {{ draft.location.coordinates.latitude.toFixed(6) }}
      </p>
      <div v-if="draft.selected" class="stack-form">
        <label class="form-field">
          图钉名称
          <input :id="`guide-pin-name-${index}`" v-model="draft.name" required maxlength="120" :disabled="saving" />
        </label>
        <label class="form-field">
          图钉说明
          <textarea :id="`guide-pin-description-${index}`" v-model="draft.description" rows="2" maxlength="2000" :disabled="saving" />
        </label>
      </div>
      <p v-if="duplicates.has(draft.place.name)" class="guide-confirm-duplicate" role="status">
        当前地图附近已有同名图钉，请确认是否仍要导入。
      </p>
    </section>
    <label v-if="creatingMap" class="form-field">
      地图名称
      <input id="guide-new-map-name" ref="mapNameInput" v-model="mapDraft.name" maxlength="120" required :disabled="saving" />
      <span class="form-help">新地图默认私人。</span>
    </label>
    <div class="guide-confirm-actions">
      <button class="button button--primary" type="submit"
        :disabled="saving || !!pickingPlace || !selected.length || missingLocation || blankName">{{
          submitLabel
        }}</button>
      <button v-if="!cityTask" class="button button--secondary" type="button" :disabled="saving || !!pickingPlace"
        @click="chooseNewMap(!creatingMap)">{{
          creatingMap ? '返回导入当前地图' : '创建新地图'
        }}</button>
      <p v-if="missingLocation" class="form-help">请为已勾选的地点选择候选或在地图上选点。</p>
      <p v-else-if="blankName" class="form-help">请填写已勾选地点的图钉名称。</p>
    </div>
    <p v-if="inputError || error" class="form-error" role="alert">{{ inputError || error }}</p>
  </form>
</template>

<style scoped>
.guide-confirmation { display: grid; gap: 14px; }
.guide-confirmation p { margin: 0; overflow-wrap: anywhere; }
.guide-confirmation textarea {
  width: 100%; min-width: 0; padding: 10px; resize: vertical; font: inherit;
  color: var(--text); background: var(--paper); border: 1px solid var(--control-line); border-radius: 8px;
}
.guide-confirm-actions, .guide-import-place-title { display: flex; align-items: center; gap: 8px 10px; flex-wrap: wrap; }
.guide-confirm-selection { display: inline-flex; align-items: center; gap: 6px; }
.guide-import-place { display: grid; gap: 8px; border-top: 1px solid var(--line); padding-top: 12px; font-size: .875rem; }
.guide-import-place h3 { margin: 0; font-size: 1rem; overflow-wrap: anywhere; }
.guide-import-match, .guide-import-recommended { font-size: .75rem; color: var(--text-secondary); }
.guide-import-match[data-status="matched"] { color: var(--accent); }
.guide-import-evidence { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 10px; margin: 0; }
.guide-import-evidence dt { color: var(--text-secondary); }
.guide-import-evidence dd { margin: 0; overflow-wrap: anywhere; }
.guide-import-candidates { display: grid; gap: 6px; list-style: none; margin: 0; padding: 0; }
.guide-import-candidate {
  display: flex;
  width: 100%;
  align-items: baseline;
  gap: 2px 10px;
  flex-wrap: wrap;
  padding: 8px 10px;
  font: inherit;
  text-align: left;
  color: var(--text);
  background: var(--paper);
  border: 1px solid var(--control-line);
  border-radius: 7px;
}
.guide-import-candidate:not(:disabled) { cursor: pointer; }
.guide-import-candidate:not(:disabled):hover, .guide-import-candidate[aria-pressed="true"] {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.guide-import-candidate:focus-visible, textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.guide-import-candidate-name { overflow-wrap: anywhere; }
.guide-import-address { flex-basis: 100%; color: var(--text-secondary); font-size: .75rem; overflow-wrap: anywhere; }
.guide-confirm-duplicate { color: var(--muted-warm, #885520); }
</style>
