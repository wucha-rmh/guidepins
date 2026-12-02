/** 个人主页与登录共用内部回跳校验，拒绝外部地址并保留原地图的分类。 */
export function mapReturnPath(value: unknown): string | undefined {
  return typeof value === 'string' && /^\/cities\/[^/?#]+(?:\/maps\/[^/?#]+)?(?:\?tab=mine)?$/.test(value)
    ? value : undefined
}

export function personalPagePath(from?: unknown): string {
  const map = mapReturnPath(from)
  return map ? `/me?from=${encodeURIComponent(map)}` : '/me'
}

export function authReturnPath(value: unknown): string {
  const map = mapReturnPath(value)
  if (map) return map
  if (value === '/?tab=mine') return value
  if (value === '/me') return value
  if (typeof value === 'string' && value.startsWith('/me?')) {
    return personalPagePath(new URLSearchParams(value.slice(4)).get('from'))
  }
  return '/'
}
