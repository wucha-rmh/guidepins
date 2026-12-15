import type { ManagedMap } from '../../types/mapManagement'
import type { MapPin } from '../../types/publicMap'

/** Java 预览接口返回的 WGS84 坐标与候选。 */
export interface GuideCoordinates {
  longitude: number
  latitude: number
}

export interface GuideCandidate {
  ref: string
  name: string
  address: string | null
  district: string | null
  coordinates: GuideCoordinates | null
}

export interface GuidePlace {
  name: string
  evidence: string
  description: string | null
  status: 'matched' | 'needs_confirmation' | 'unresolved'
  searchStatus: 'found' | 'empty' | 'error' | 'not_searched' | 'budget_exhausted'
  candidates: GuideCandidate[]
  recommendedRef: string | null
  reason: string
}

export interface GuidePreview {
  status: 'complete' | 'partial'
  places: GuidePlace[]
  warning?: string | null
}

/** 同一份预览中的确认草稿，在浮窗收起或重建后继续使用。 */
export interface GuidePinDraft {
  place: GuidePlace
  selected: boolean
  name: string
  description: string
  location: { coordinates: GuideCoordinates; candidateRef?: string } | null
}

export interface GuideImportSelection {
  placeName: string
  name: string
  description: string | null
  candidateRef?: string
  manualCoordinates?: GuideCoordinates
}

export type GuideImportInput = { guideUrl: string; guideText?: string } | { guideUrl?: string; guideText: string }

export interface GuideImportTarget {
  mapId: string | null
  cityId: string
  cityName: string
  name: string
}

export interface GuideImportMapDraft {
  enabled: boolean
  name: string
}

/** 同一份预览可保存到原地图，或以给出的地图名称创建新地图。 */
export interface GuideImportConfirmationInput {
  places: GuideImportSelection[]
  mapName?: string
}

export interface GuideImportSaved {
  pins: MapPin[]
  map?: ManagedMap
}

export type GuideImportTask = { importId: string; mapId: string | null; cityId: string } & (
  | { status: 'queued' | 'running' | 'cancelling' }
  | { status: 'cancelled'; expiresAt: string }
  | { status: 'completed'; expiresAt: string; preview: GuidePreview }
  | { status: 'failed'; expiresAt: string; error: { code: string; message: string } }
)

export function isActiveGuideImport(task?: GuideImportTask): boolean {
  return task?.status === 'queued' || task?.status === 'running' || task?.status === 'cancelling'
}
