export const PERSONAL_SETTINGS_PATH = '/settings/profile'

/** 设置与登录共用地图回跳校验，拒绝外部地址并保留原地图的分类。 */
export function mapReturnPath(value: unknown): string | undefined {
  return typeof value === 'string' && /^\/cities\/[^/?#]+(?:\/maps\/[^/?#]+)?(?:\?tab=mine)?$/.test(value)
    ? value : undefined
}

export function personalPagePath(from?: unknown): string {
  const map = mapReturnPath(from)
  return map ? `${PERSONAL_SETTINGS_PATH}?from=${encodeURIComponent(map)}` : PERSONAL_SETTINGS_PATH
}

export function authReturnPath(value: unknown): string {
  const map = mapReturnPath(value)
  if (map) return map
  if (value === '/?tab=mine') return value
  if (typeof value === 'string') {
    const path = value.split('?', 1)[0]
    if (path === PERSONAL_SETTINGS_PATH || path === '/me') {
      return personalPagePath(new URLSearchParams(value.slice(path.length + 1)).get('from'))
    }
  }
  return '/'
}
