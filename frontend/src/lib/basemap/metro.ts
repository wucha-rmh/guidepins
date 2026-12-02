import catalog from './metroCatalog.json'

/**
 * 地铁图层的可用性：制包时只有部分地市把地铁线和站点写进了 pmtiles。
 * 这里按地市代码白名单控制样式里是否声明 metro_* 图层——
 * 缺图层的城市若照旧声明，MapLibre 会在每次查询时报错。
 */
const metroCities = new Set(['320100', '320200', '320300', '320400', '320500', '320600', '321100'])

/** 网站地图的地铁显示偏好；总开关不清空当前城市的选线记录。 */
export interface MetroDisplayOptions {
  enabled: boolean
  hiddenLineRefs: readonly string[]
}

export interface MetroLine {
  ref: string
  colour: string
  stationIds: readonly string[]
}

/** 由本地源数据导出的完整城市目录，不依赖当前视野中恰好加载了哪些瓦片。 */
export function metroLinesFor(code: string): readonly MetroLine[] {
  return (catalog as Record<string, MetroLine[]>)[code] ?? []
}

/** 取可见线路站点的并集：换乘站只要仍属于一条可见线路，就保留图标。 */
export function metroSelectionFor(code: string, display: MetroDisplayOptions) {
  const lines = display.enabled
    ? metroLinesFor(code).filter(line => !display.hiddenLineRefs.includes(line.ref))
    : []
  return {
    refs: lines.map(line => line.ref),
    stationIds: [...new Set(lines.flatMap(line => [...line.stationIds]))],
  }
}

export function hasMetroLayers(code: string): boolean {
  return metroCities.has(code)
}
