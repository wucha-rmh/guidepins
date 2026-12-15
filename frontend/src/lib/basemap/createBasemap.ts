import {
  LngLatBounds, Map, NavigationControl, ScaleControl, addProtocol, removeProtocol, setWorkerUrl,
  type GeoJSONSource, type LngLatBoundsLike, type FilterSpecification,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { FetchSource, PMTiles, Protocol } from 'pmtiles'
import { fetchCityBoundary } from '../../api/city'
import type { City } from '../../types/city'
import type { MapPin } from '../../types/publicMap'
import type { GuideCoordinates } from '../../features/guideImport/types'
import { boundaryCollection, buildBoundaryLayers } from './boundary'
import { hasMetroLayers, metroSelectionFor, type MetroDisplayOptions } from './metro'
import { registerMetroStationIcon } from './metroStationIcon'
import { createPinOverlay, type DraftPoint } from './pinLayers'
import { createGuidePreviewLayer, type GuidePreviewPoint } from './guidePreviewLayer'
import { createBasemapStyle } from './style'
import { urbanViewFor } from './views'

// 交由 Vite 输出独立 Worker 资源，避免依赖预构建改变 MapLibre 的相对路径。
setWorkerUrl(workerUrl)

interface BasemapEvents {
  ready: () => void
  failed: (message: string) => void
  /** 点击图钉或被点击空白处清空选中时回调，空串表示清空。 */
  pinSelected: (pinId: string) => void
  /** 放置模式下点选空白处，回传该处坐标。 */
  mapPicked: (point: DraftPoint) => void
  /** 拖动编辑草稿时回传新坐标。 */
  draftMoved: (point: DraftPoint) => void
}

function failureMessage(cause: unknown): string {
  if (typeof cause === 'object' && cause !== null && 'status' in cause && cause.status === 404) {
    return '底图文件不存在，请确认文件已就绪后重试。'
  }
  return '底图读取失败，请检查网络和地图服务后重试。'
}

/** 当前只有一个地图视口；每次创建独立协议缓存，重试时不复用失败的归档请求。 */
export function createBasemap(container: HTMLElement, city: City, events: BasemapEvents) {
  const archiveUrl = new URL(city.basemapPath, window.location.origin)
  if (!['http:', 'https:'].includes(archiveUrl.protocol)) throw new Error('底图地址无效，请联系管理员。')
  const { west, south, east, north } = city.bounds
  const bounds: LngLatBoundsLike = [[west, south], [east, north]]
  // 视野锁在城市范围内：留 3% 余量以便贴边图钉仍可点选，再往外拖不动。
  const padX = Math.max((east - west) * 0.03, 0.01)
  const padY = Math.max((north - south) * 0.03, 0.01)
  const viewBounds: LngLatBoundsLike = [[west - padX, south - padY], [east + padX, north + padY]]
  // 首屏落在主城区，全市轮廓改由「查看全市」按钮进入。
  const urban = urbanViewFor(city)
  const lifecycle = new AbortController()
  const source = new FetchSource(archiveUrl.href)
  const protocol = new Protocol()
  // PMTiles 头部请求也绑定视口生命周期，避免超时或离开页面后仍悬挂。
  protocol.add(new PMTiles({
    getKey: () => source.getKey(),
    getBytes: (offset, length, signal, etag) => {
      const request = new AbortController()
      const abort = () => request.abort()
      lifecycle.signal.addEventListener('abort', abort, { once: true })
      signal?.addEventListener('abort', abort, { once: true })
      if (lifecycle.signal.aborted || signal?.aborted) abort()
      return source.getBytes(offset, length, request.signal, etag).finally(() => {
        lifecycle.signal.removeEventListener('abort', abort)
        signal?.removeEventListener('abort', abort)
      })
    },
  }))
  addProtocol('pmtiles', protocol.tile)
  let map: Map
  try {
    map = new Map({
      container,
      style: createBasemapStyle(archiveUrl.href, { metro: hasMetroLayers(city.code), metroLineLabels: true }),
      center: urban.center,
      zoom: urban.zoom,
      maxBounds: viewBounds,
      minZoom: 7, maxZoom: 20,
      renderWorldCopies: false,
      dragRotate: false, pitchWithRotate: false,
      // URL Hash 留给页面路由，地图交互不改写路由。
      hash: false,
      localIdeographFontFamily: 'Microsoft YaHei, PingFang SC, sans-serif',
      locale: {
        'NavigationControl.ZoomIn': '放大', 'NavigationControl.ZoomOut': '缩小',
        'AttributionControl.ToggleAttribution': '地图数据来源', 'Map.Title': `${city.name}底图`,
      },
    })
  } catch {
    lifecycle.abort()
    removeProtocol('pmtiles')
    throw new Error('无法初始化地图，请检查浏览器是否支持 WebGL，或刷新后重试。')
  }

  let disposed = false
  let metroDisplay: MetroDisplayOptions = { enabled: true, hiddenLineRefs: [] }
  let layersReady = false
  function applyMetroDisplay() {
    if (disposed || !layersReady) return
    const selection = metroSelectionFor(city.code, metroDisplay)
    const lineFilter: FilterSpecification = ['all',
      ['!=', ['get', 'service_type'], 'through_express_service'],
      ['in', ['get', 'ref'], ['literal', selection.refs]],
    ]
    for (const layer of ['metro-lines', 'metro-line-labels']) {
      if (map.getLayer(layer)) map.setFilter(layer, lineFilter)
    }
    if (map.getLayer('metro-stations')) {
      // 只对可见线路关联的站点绘制图标，站名及其原有排版保持不变。
      map.setPaintProperty('metro-stations', 'icon-opacity', selection.stationIds.length
        ? ['case', ['in', ['get', 'station_id'], ['literal', selection.stationIds]], 1, 0]
        : 0)
    }
  }
  const disposeMetroIcon = hasMetroLayers(city.code) ? registerMetroStationIcon(map) : () => {}
  let failed = false
  let timeout: ReturnType<typeof setTimeout> | undefined
  function fail(message: string) {
    if (disposed || failed) return
    failed = true
    clearTimeout(timeout)
    lifecycle.abort()
    events.failed(message)
  }
  function watchLoading() {
    if (disposed || failed || timeout !== undefined) return
    timeout = setTimeout(() => fail('底图加载超时，请检查网络后重试。'), 20000)
  }
  const resizeObserver = new ResizeObserver(() => { if (!disposed) map.resize() })
  map.on('error', ({ error }) => {
    if ('name' in error && error.name === 'AbortError') return
    // 个别标注缺字形只影响那一行文字，不该让整幅底图进入失败态。
    if (error instanceof Error && error.message.includes('glyph')) return
    fail(failureMessage(error))
  })
  map.on('dataloading', watchLoading)
  map.on('idle', () => {
    clearTimeout(timeout)
    timeout = undefined
    if (!disposed && !failed) events.ready()
  })
  map.on('webglcontextlost', () => fail('地图绘制已中断，请重试加载底图。'))
  // 图钉图层要等样式加载完成才能添加；此前收到的图钉由 overlay 自行保存。
  const guidePreview = createGuidePreviewLayer(map)
  const pinOverlay = createPinOverlay(map, {
    onPinSelect: (pinId) => { if (!disposed) events.pinSelected(pinId) },
    onMapPick: (point) => { if (!disposed) events.mapPicked(point) },
    onDraftMove: (point) => { if (!disposed) events.draftMoved(point) },
  })
  /** 市界遮罩只是低缩放级别下的观感参考，取不到数据就保持无遮罩，不影响底图可用。 */
  async function loadBoundary() {
    try {
      const boundary = await fetchCityBoundary(city.code, lifecycle.signal)
      if (disposed) return
      const layers = buildBoundaryLayers(boundary, city)
      if (!layers) return
      // 目标源由样式预先建好（空集合），这里补入遮罩与描边。
      const target = map.getSource('cityLimit') as GeoJSONSource | undefined
      target?.setData(boundaryCollection(layers))
    } catch {
      // 让路给底图本身；失败原因不在这里提示。
    }
  }
  map.on('load', () => {
    if (disposed) return
    layersReady = true
    applyMetroDisplay()
    pinOverlay.install()
    guidePreview.install()
    void loadBoundary()
  })
  map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
  map.addControl(new ScaleControl({ maxWidth: 110, unit: 'metric' }), 'bottom-left')
  resizeObserver.observe(container)
  watchLoading()

  return {
    /** 可在底图加载前设置；重试或切城后在图层就绪时应用最近一次选择。 */
    setMetroDisplay(value: MetroDisplayOptions) {
      metroDisplay = { ...value }
      applyMetroDisplay()
    },
    fitCity: () => map.fitBounds(bounds, { padding: 32, duration: 300 }),
    /** 回到主城区首屏；从全市轮廓切回街区细节。 */
    fitUrban: () => map.flyTo({ center: urban.center, zoom: urban.zoom, duration: 600 }),
    setPins(nextPins: MapPin[], selectedId: string) {
      pinOverlay.update(nextPins, selectedId)
    },
    setGuidePreview(points: GuidePreviewPoint[]) {
      guidePreview.update(points)
    },
    focusGuidePoint(point: GuideCoordinates, offset: [number, number]) {
      if (!disposed && layersReady) {
        map.easeTo({ center: [point.longitude, point.latitude], zoom: Math.max(15, map.getZoom()), offset, duration: 350 })
      }
    },
    /** 编辑中的草稿位置；传 null 清除虚线圆环。 */
    setDraftPin(nextDraft: DraftPoint | null) {
      pinOverlay.setDraft(nextDraft)
    },
    /** 放置新图钉时启用点选取点与十字光标。 */
    setPicking(enabled: boolean) {
      pinOverlay.setPicking(enabled)
    },
    /** 打开公共地图时把视野收到图钉范围；没有图钉时保持地市范围。 */
    fitPins(nextPins: MapPin[]) {
      if (nextPins.length === 0 || disposed) return
      const target = new LngLatBounds()
      for (const pin of nextPins) target.extend([pin.longitude, pin.latitude])
      map.fitBounds(target, { padding: 96, maxZoom: 16, duration: 300 })
    },
    destroy() {
      disposed = true
      disposeMetroIcon()
      clearTimeout(timeout)
      lifecycle.abort()
      resizeObserver.disconnect()
      guidePreview.destroy()
      pinOverlay.destroy()
      map.remove()
      removeProtocol('pmtiles')
    },
  }
}
