import { computed, inject, onScopeDispose, provide, reactive, ref, shallowReactive, watch, type InjectionKey } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '../../api/client'
import { ApiError } from '../../api/response'
import { useAuth } from '../../composables/useAuth'
import { cancelGuideImport, confirmGuideImport, createGuideImport, getGuideImport } from './api'
import { isActiveGuideImport, type GuideImportConfirmationInput, type GuideImportInput, type GuideImportMapDraft,
  type GuideImportSaved, type GuideImportTarget, type GuideImportTask, type GuidePinDraft } from './types'

interface Entry extends GuideImportTarget {
  key: string
  controller: AbortController
  task?: GuideImportTask
  expiryTimer?: number
  busy: boolean
  error: string
  stopping: boolean
  stopError: string
  drafts: GuidePinDraft[]
  mapDraft: GuideImportMapDraft
  confirming: boolean
  confirmError: string
  saved?: GuideImportSaved
}

function targetKey(target: GuideImportTarget) {
  return target.mapId ?? `city:${target.cityId}`
}

function waitToPoll(signal: AbortSignal) {
  return new Promise<void>(resolve => {
    const finish = () => {
      window.clearTimeout(timer)
      signal.removeEventListener('abort', finish)
      resolve()
    }
    const timer = window.setTimeout(finish, 1500)
    signal.addEventListener('abort', finish, { once: true })
    if (signal.aborted) finish()
  })
}

/** 每张地图及每座城市可各自保有任务，轮询跟随当前账号。 */
function createGuideImportTasks() {
  const auth = useAuth()
  const route = useRoute()
  const entries = shallowReactive(new Map<string, Entry>())
  const openedTarget = ref('')
  const visibleTarget = ref('')

  function discard(entry: Entry) {
    entry.controller.abort()
    window.clearTimeout(entry.expiryTimer)
    entries.delete(entry.key)
  }

  function dismiss(entry: Entry) {
    if (!entry.confirming && (entry.task || !entry.busy) && !isActiveGuideImport(entry.task)) discard(entry)
  }

  function hide() {
    openedTarget.value = ''
  }

  function clear() {
    hide()
    for (const entry of entries.values()) discard(entry)
  }

  function publish(entry: Entry, task: GuideImportTask) {
    // 停止与轮询可能同时返回，已到达的终态不能被旧的运行快照覆盖。
    if (entry.task && 'expiresAt' in entry.task) return
    if (task.status === 'queued' && entry.task && entry.task.status !== 'queued') return
    entry.task = task
    if (task.status === 'completed') {
      entry.drafts = reactive(task.preview.places.map(place => {
        const candidate = place.candidates.find(item => item.ref === place.recommendedRef && item.coordinates)
        return {
          place, selected: !!candidate, name: place.name, description: place.description ?? '',
          location: candidate?.coordinates ? { candidateRef: candidate.ref, coordinates: candidate.coordinates } : null,
        }
      }))
    }
    if (!('expiresAt' in task)) return

    entry.stopError = ''
    entry.expiryTimer = window.setTimeout(() => expire(entry), Math.max(0, Date.parse(task.expiresAt) - Date.now()))
  }

  function expire(entry: Entry) {
    if (entry.confirming) return
    if (visibleTarget.value !== entry.key) discard(entry)
    else {
      entry.task = undefined
      entry.drafts = []
      entry.confirmError = ''
      if (!entry.saved) entry.error = '攻略任务已过期，请重新分析。'
    }
  }

  function handleError(entry: Entry, cause: unknown, stopping = false) {
    auth.handleAuthError(cause)
    if (entry.controller.signal.aborted) return
    if (cause instanceof ApiError && (cause.status === 403 || cause.status === 404) && entry.task) {
      window.clearTimeout(entry.expiryTimer)
      entry.task = undefined
      entry.stopError = ''
      entry.error = '攻略任务已过期或不可访问，请重新分析。'
    } else if (stopping) {
      if (isActiveGuideImport(entry.task)) entry.stopError = errorMessage(cause)
    } else if (!entry.task || isActiveGuideImport(entry.task)) {
      entry.error = errorMessage(cause)
    }
  }

  async function track(entry: Entry, input?: GuideImportInput) {
    if (entry.busy) return
    const { signal } = entry.controller
    entry.busy = true
    entry.error = ''
    try {
      if (input) {
        const task = await createGuideImport(entry, input, signal)
        if (!signal.aborted) publish(entry, task)
      }
      while (!signal.aborted && entry.task && isActiveGuideImport(entry.task)) {
        await waitToPoll(signal)
        if (signal.aborted || !entry.task || !isActiveGuideImport(entry.task)) break
        const previous = entry.task
        const task = await getGuideImport(entry, previous.importId, signal)
        if (!signal.aborted && entry.task === previous) publish(entry, task)
      }
    } catch (cause) {
      if (!signal.aborted) handleError(entry, cause)
    } finally {
      entry.busy = false
    }
  }

  function submit(target: GuideImportTarget, input: GuideImportInput) {
    const key = targetKey(target)
    const previous = entries.get(key)
    if (previous) {
      if (previous.busy || previous.stopping || previous.confirming || isActiveGuideImport(previous.task)) return
      discard(previous)
    }
    const entry = shallowReactive<Entry>({
      ...target, key, busy: false, error: '', stopping: false, stopError: '', controller: new AbortController(),
      drafts: [], mapDraft: reactive({ enabled: target.mapId === null, name: `${target.cityName}攻略地图` }),
      confirming: false, confirmError: '',
    })
    entries.set(key, entry)
    void track(entry, input)
  }

  async function stop(entry: Entry) {
    const task = entry.task
    if (!task || entry.stopping || (task.status !== 'queued' && task.status !== 'running')) return
    const { signal } = entry.controller
    entry.stopping = true
    entry.stopError = ''
    try {
      const snapshot = await cancelGuideImport(entry, task.importId, signal)
      if (signal.aborted || !entry.task) return
      publish(entry, snapshot)
      if (!entry.busy && isActiveGuideImport(entry.task)) void track(entry)
    } catch (cause) {
      if (!signal.aborted) handleError(entry, cause, true)
    } finally {
      entry.stopping = false
    }
  }

  async function confirm(entry: Entry, input: GuideImportConfirmationInput) {
    const task = entry.task
    const ownerId = auth.user.value?.id
    if (!ownerId || task?.status !== 'completed' || entry.confirming || entry.saved) return
    const { signal } = entry.controller
    entry.confirming = true
    entry.confirmError = ''
    try {
      const result = await confirmGuideImport(entry, task.importId, input, ownerId, signal)
      if (signal.aborted) return
      entry.saved = result
      return result
    } catch (cause) {
      if (signal.aborted) return
      auth.handleAuthError(cause)
      if (!signal.aborted) entry.confirmError = errorMessage(cause)
    } finally {
      entry.confirming = false
      if (!signal.aborted && Date.parse(task.expiresAt) <= Date.now()) expire(entry)
    }
  }

  watch([() => route.params.cityId, () => route.params.mapId], hide, { flush: 'sync' })
  watch([() => auth.user.value?.id, () => auth.state.value], clear, { flush: 'sync' })
  onScopeDispose(clear)
  return { entries, openedTarget, visibleTarget, hide, dismiss, submit, stop, confirm, resume: (entry: Entry) => track(entry) }
}

const guideImportKey: InjectionKey<ReturnType<typeof createGuideImportTasks>> = Symbol('guideImportTasks')

export function provideGuideImportTasks() {
  provide(guideImportKey, createGuideImportTasks())
}

export function useGuideImportTasks() {
  const tasks = inject(guideImportKey)
  if (!tasks) throw new Error('攻略任务未初始化')
  return tasks
}

export function useGuideImport(target: () => GuideImportTarget, allowed: () => boolean) {
  const tasks = useGuideImportTasks()
  const key = computed(() => targetKey(target()))
  const entry = computed(() => tasks.entries.get(key.value))
  const open = computed(() => allowed() && tasks.openedTarget.value === key.value)
  watch([open, key], ([visible, id]) => {
    tasks.visibleTarget.value = visible ? id : ''
  }, { immediate: true, flush: 'sync' })
  onScopeDispose(() => { tasks.visibleTarget.value = '' })

  return {
    open, entry, close: tasks.hide,
    task: computed(() => entry.value?.task),
    show: () => { if (allowed()) tasks.openedTarget.value = key.value },
    submit: (input: GuideImportInput) => { if (open.value) tasks.submit(target(), input) },
    confirm: (input: GuideImportConfirmationInput) => open.value && entry.value ? tasks.confirm(entry.value, input) : undefined,
    stop: () => { if (entry.value) void tasks.stop(entry.value) },
    resume: () => { if (entry.value) void tasks.resume(entry.value) },
  }
}
