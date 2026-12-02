/**
 * Wind threads from the last Run, drawn at three densities.
 *
 * Far away only the long district threads are shown. Closer in, the street
 * sheet replaces them. Beside the buildings, the short 2.5 m threads replace
 * that. The camera height chooses the layer. Nothing here is a CFD solve.
 */
import {
  ArcType,
  Cartesian3,
  Color,
  ColorMaterialProperty,
  type Entity,
  type Viewer,
} from 'cesium'

import { sampleDemHeightClamped } from './demProvider'
import { speedColour } from './windTraces'

export type WindLevel = 'district' | 'street' | 'building'

export interface WindThreadFeature {
  type: 'Feature'
  properties?: { speedMps?: number; aglM?: number; layer?: string }
  geometry?: { type: string; coordinates?: number[][] }
}

export interface WindLayerPicture {
  status: string
  note: string
  direction: string
  inletMps: number
  cellM?: number
  closeCellM?: number
  layers: Record<WindLevel, { count: number; features: WindThreadFeature[] }>
}

const WIDTH: Record<WindLevel, number> = {
  district: 2.2,
  street: 1.45,
  building: 1.1,
}

const ORDER: WindLevel[] = ['district', 'street', 'building']

/** Camera height above the ellipsoid. The whole district sits near 1–2 km. */
export function windLevel(cameraHeightM: number): WindLevel {
  if (cameraHeightM > 1400) return 'district'
  if (cameraHeightM > 480) return 'street'
  return 'building'
}

export interface WindLodHandle {
  show: (level: WindLevel) => void
  recolor: (scale: number) => void
  dispose: () => void
  readonly level: WindLevel
}

const EMPTY: WindLodHandle = {
  show: () => undefined,
  recolor: () => undefined,
  dispose: () => undefined,
  level: 'district',
}

export function addWindLod(
  viewer: Viewer,
  picture: WindLayerPicture | null,
  speedScale = 1,
): WindLodHandle {
  if (!picture?.layers) return EMPTY
  const groups = new Map<WindLevel, Entity[]>()
  const painted: Array<{ entity: Entity; speed: number; level: WindLevel }> = []

  for (const level of ORDER) {
    const entities: Entity[] = []
    const features = picture.layers[level]?.features ?? []
    for (const feature of features) {
      const coords = feature.geometry?.coordinates
      if (!coords || coords.length < 2) continue
      const positions: number[] = []
      for (const point of coords) {
        if (point.length < 2) continue
        const [lon, lat, agl] = point
        const ground = sampleDemHeightClamped(lon, lat) ?? 0
        positions.push(lon, lat, ground + (agl ?? 0))
      }
      if (positions.length < 6) continue
      const speed = Number(feature.properties?.speedMps ?? 0)
      const entity = viewer.entities.add({
        name: `Wind ${level}`,
        show: false,
        polyline: {
          positions: Cartesian3.fromDegreesArrayHeights(positions),
          width: WIDTH[level],
          clampToGround: false,
          arcType: ArcType.NONE,
          material: Color.fromCssColorString(speedColour(speed, speedScale)).withAlpha(0.9),
        },
      })
      entities.push(entity)
      painted.push({ entity, speed, level })
    }
    groups.set(level, entities)
  }

  let level: WindLevel = 'district'
  const repaint = () => {
    if (!viewer.isDestroyed()) viewer.scene.requestRender()
  }
  const show = (next: WindLevel) => {
    level = next
    for (const name of ORDER) {
      const on = name === next
      for (const entity of groups.get(name) ?? []) entity.show = on
    }
    repaint()
  }
  const recolor = (scale: number) => {
    for (const item of painted) {
      const graphic = item.entity.polyline
      if (!graphic) continue
      graphic.material = new ColorMaterialProperty(
        Color.fromCssColorString(speedColour(item.speed, scale)).withAlpha(0.9),
      )
    }
    repaint()
  }
  show('district')
  const timers = [window.setTimeout(repaint, 60), window.setTimeout(repaint, 280)]
  return {
    show,
    recolor,
    get level() {
      return level
    },
    dispose: () => {
      for (const timer of timers) window.clearTimeout(timer)
      if (viewer.isDestroyed()) return
      for (const entities of groups.values()) {
        for (const entity of entities) viewer.entities.remove(entity)
      }
      viewer.scene.requestRender()
    },
  }
}
