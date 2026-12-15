import type { FeatureCollection, Point } from 'geojson'
import type { GeoJSONSource, Map } from 'maplibre-gl'
import type { GuideCoordinates } from '../../features/guideImport/types'

export interface GuidePreviewPoint extends GuideCoordinates {
  ref: string
  focused: boolean
}

const SOURCE = 'guide-import-preview'
const LAYER = 'guide-import-preview-points'

/** 预览只使用临时图层，不占用地图图钉、草稿或命中测试的数据。 */
export function createGuidePreviewLayer(map: Map) {
  let installed = false
  let points: GuidePreviewPoint[] = []

  function remove() {
    if (map.getLayer(LAYER)) map.removeLayer(LAYER)
    if (map.getSource(SOURCE)) map.removeSource(SOURCE)
  }

  function sync() {
    if (!installed) return
    if (!points.length) {
      remove()
      return
    }
    const data: FeatureCollection<Point> = {
      type: 'FeatureCollection',
      features: points.map(point => ({
        type: 'Feature', id: point.ref,
        geometry: { type: 'Point', coordinates: [point.longitude, point.latitude] },
        properties: { focused: point.focused },
      })),
    }
    const source = map.getSource<GeoJSONSource>(SOURCE)
    if (source) {
      source.setData(data)
      return
    }
    map.addSource(SOURCE, { type: 'geojson', data })
    map.addLayer({
      id: LAYER, type: 'circle', source: SOURCE,
      layout: { 'circle-sort-key': ['case', ['get', 'focused'], 1, 0] },
      paint: {
        'circle-radius': ['case', ['get', 'focused'], 9, 6],
        'circle-color': ['case', ['get', 'focused'], '#0c5379', '#2588af'],
        'circle-stroke-color': '#fffefa',
        'circle-stroke-width': 2,
      },
    })
  }

  return {
    install() { installed = true; sync() },
    update(next: GuidePreviewPoint[]) { points = next; sync() },
    destroy() { if (installed) remove(); installed = false; points = [] },
  }
}
