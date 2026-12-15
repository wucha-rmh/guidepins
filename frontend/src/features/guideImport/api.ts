import { apiRequest } from '../../api/client'
import { isManagedMap } from '../../api/mapManagement'
import { isMapPin } from '../../api/publicMap'
import type { GuideCandidate, GuideImportConfirmationInput, GuideImportInput, GuideImportSaved, GuideImportTarget,
  GuideImportTask, GuidePlace, GuidePreview } from './types'

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function optionalText(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

function candidate(value: unknown): value is GuideCandidate {
  if (!record(value) || !text(value.ref) || !text(value.name) ||
    !optionalText(value.address) || !optionalText(value.district)) return false
  const point = value.coordinates
  return point === null || (record(point) && typeof point.longitude === 'number' &&
    Math.abs(point.longitude) <= 180 && typeof point.latitude === 'number' && Math.abs(point.latitude) <= 90)
}

function place(value: unknown): value is GuidePlace {
  return record(value) && text(value.name) && text(value.evidence) && optionalText(value.description) &&
    text(value.reason) && optionalText(value.recommendedRef) &&
    ['matched', 'needs_confirmation', 'unresolved'].some(status => status === value.status) &&
    ['found', 'empty', 'error', 'not_searched', 'budget_exhausted'].some(status => status === value.searchStatus) &&
    Array.isArray(value.candidates) && value.candidates.length <= 5 && value.candidates.every(candidate)
}

function preview(value: unknown): value is GuidePreview {
  return record(value) && (value.status === 'complete' || value.status === 'partial') &&
    (value.warning === undefined || optionalText(value.warning)) &&
    Array.isArray(value.places) && value.places.length <= 5 && value.places.every(place)
}

/** 根据原始地市或地图核对任务，避免把异步结果用于其他目的地。 */
function parseTask(value: unknown, { mapId, cityId }: GuideImportTarget, importId?: string): GuideImportTask {
  const invalid = () => new Error('攻略预览数据格式有误，请稍后重试。')
  if (!record(value) || !text(value.importId) || value.mapId !== mapId ||
    (value.cityId !== cityId && !(mapId !== null && value.cityId === undefined)) ||
    (importId !== undefined && value.importId !== importId)) throw invalid()
  const identity = { importId: value.importId, mapId, cityId }
  if (value.status === 'queued' || value.status === 'running' || value.status === 'cancelling') {
    return { ...identity, status: value.status }
  }
  const expiresAt = value.expiresAt
  if (!text(expiresAt) || !Number.isFinite(Date.parse(expiresAt))) throw invalid()
  if (value.status === 'cancelled') return { ...identity, status: 'cancelled', expiresAt }
  if (value.status === 'completed' && record(value.preview) &&
    value.preview.taskId === identity.importId && preview(value.preview)) {
    return { ...identity, status: 'completed', expiresAt, preview: value.preview }
  }
  if (value.status === 'failed' && record(value.error) && text(value.error.code) && text(value.error.message)) {
    return { ...identity, status: 'failed', expiresAt, error: { code: value.error.code, message: value.error.message } }
  }
  throw invalid()
}

function path(target: GuideImportTarget, importId?: string) {
  const base = target.mapId ? `/api/maps/${encodeURIComponent(target.mapId)}` : `/api/cities/${encodeURIComponent(target.cityId)}`
  return `${base}/pin-imports${importId ? `/${encodeURIComponent(importId)}` : ''}`
}

export async function createGuideImport(target: GuideImportTarget, body: GuideImportInput, signal: AbortSignal) {
  return parseTask(await apiRequest(path(target), { method: 'POST', body, signal }), target)
}

export async function getGuideImport(target: GuideImportTarget, importId: string, signal: AbortSignal) {
  return parseTask(await apiRequest(path(target, importId), { signal }), target, importId)
}

export async function cancelGuideImport(target: GuideImportTarget, importId: string, signal: AbortSignal) {
  return parseTask(await apiRequest(path(target, importId), { method: 'DELETE', signal }), target, importId)
}

function savedPins(value: unknown, count: number) {
  if (!Array.isArray(value) || value.length !== count || !value.every(isMapPin)) {
    throw new Error('导入结果格式有误，请刷新地图核对已保存的图钉。')
  }
  return value
}

export async function confirmGuideImport(target: GuideImportTarget, importId: string, input: GuideImportConfirmationInput,
                                         ownerId: string, signal: AbortSignal): Promise<GuideImportSaved> {
  const { mapName, places } = input
  const base = path(target, importId)
  if (mapName === undefined) {
    const result = await apiRequest(`${base}/confirm`, { method: 'POST', body: { places }, signal })
    return { pins: savedPins(result, places.length) }
  }
  const result = await apiRequest(`${base}/create-map`, { method: 'POST', body: { name: mapName, places }, signal })
  if (!record(result) || !isManagedMap(result.map) || result.map.cityId !== target.cityId ||
    result.map.ownerId !== ownerId || result.map.visibility !== 'private') {
    throw new Error('新地图返回的数据格式有误，请从「我的地图」核对创建结果。')
  }
  return { map: result.map, pins: savedPins(result.pins, places.length) }
}
