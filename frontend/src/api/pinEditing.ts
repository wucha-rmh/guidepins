import { apiRequest } from './client'
import { isMapPin } from './publicMap'
import type { MapPin } from '../types/publicMap'
import type { PinCoordinates } from '../types/pinEditing'

// 图钉写入接口与前端校验。长度上限与后端 PinBody 保持一致，先拦一次再请求，避免不必要的往返。
const NAME_LIMIT = 120
const DESCRIPTION_LIMIT = 2000
export const PIN_IMAGE_URL_LIMIT = 2048

type PinWrite = PinCoordinates & { name: string; description: string | null; imageUrl: string }

function pinRecord(value: unknown): MapPin {
  if (!isMapPin(value)) throw new Error('图钉数据格式有误，请刷新确认。')
  return value
}

/** POST /api/maps/{mapId}/pins：在地图上新增一枚图钉。 */
export async function createPin(mapId: string, body: PinWrite) {
  const data = await apiRequest(`/api/maps/${encodeURIComponent(mapId)}/pins`, {
    method: 'POST',
    body,
  })
  return pinRecord(data)
}

/** PATCH /api/maps/{mapId}/pins/{pinId}：保存名称、说明、坐标和图片链接。 */
export async function updatePin(mapId: string, pinId: string, body: PinWrite) {
  const data = await apiRequest(
    `/api/maps/${encodeURIComponent(mapId)}/pins/${encodeURIComponent(pinId)}`, {
      method: 'PATCH',
      body,
    })
  return pinRecord(data)
}

/** DELETE /api/maps/{mapId}/pins/{pinId}：成功后统一外层 data 为 null，无需解析。 */
export async function deletePin(mapId: string, pinId: string): Promise<void> {
  await apiRequest(`/api/maps/${encodeURIComponent(mapId)}/pins/${encodeURIComponent(pinId)}`, { method: 'DELETE' })
}

export function validatePinName(name: string): string {
  const value = name.trim()
  if (!value) throw new Error('图钉名称不能为空。')
  if (value.length > NAME_LIMIT) throw new Error(`图钉名称不能超过 ${NAME_LIMIT} 个字符。`)
  return value
}

/** 说明允许留空；留空时提交 null，与后端「null 表示清空说明」一致。 */
export function validatePinDescription(description: string): string | null {
  const value = description.trim()
  if (!value) return null
  if (value.length > DESCRIPTION_LIMIT) throw new Error(`图钉说明不能超过 ${DESCRIPTION_LIMIT} 个字符。`)
  return value
}

/** 与后端约定空字符串清除图片，浏览器统一编码可用的链接。 */
export function validatePinImageUrl(imageUrl: string): string {
  const value = imageUrl.trim()
  if (!value) return ''
  let url: URL
  try {
    if (!/^https:\/\//i.test(value)) throw new Error()
    url = new URL(value)
  } catch {
    throw new Error('请输入有效的 HTTPS 图片链接。')
  }
  if (url.username || url.password || url.href.length > PIN_IMAGE_URL_LIMIT) {
    throw new Error('请输入有效的 HTTPS 图片链接。')
  }
  return url.href
}

export function validatePinCoordinates(longitude: number, latitude: number): PinCoordinates {
  if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) throw new Error('经度需在 -180 至 180 之间。')
  if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) throw new Error('纬度需在 -90 至 90 之间。')
  return { longitude, latitude }
}

/** 拖动时把坐标收进合法范围并保留 6 位小数（约 0.1 米），避免提交浮点噪声。 */
export function normalizeCoordinates({ longitude, latitude }: PinCoordinates): PinCoordinates {
  const round = (value: number) => Math.round(value * 1e6) / 1e6
  return {
    longitude: round(Math.min(180, Math.max(-180, longitude))),
    latitude: round(Math.min(90, Math.max(-90, latitude))),
  }
}
