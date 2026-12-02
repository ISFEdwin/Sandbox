/**
 * Wind threads from the last Run, drawn as additive sheets.
 *
 * Far away, the district sheet. Closer, the street sheet is added, then the
 * sheet beside buildings, then the facade sheet. A closer view does not
 * remove the street threads. Nothing here is a CFD solve.
 */
import {
  ArcType,
  Cartesian2,
  Cartesian3,
  Color,
  ColorMaterialProperty,
  ConstantProperty,
  Ellipsoid,
  type Entity,
  type Viewer,
} from 'cesium'

import { sampleDemHeightClamped, whenDemReady } from './demProvider'
import { speedColour } from './windTraces'

export type WindLevel = 'district' | 'street' | 'building' | 'facade'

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
  layers: { [key in WindLevel]?: { count: number; features: WindThreadFeature[] } }
}

/** One stroke per thread. Wide enough to read as a channel, not a stack of copies. */
const WIDTH: Record<WindLevel, number> = {
  district: 2.8,
  street: 3.4,
  building: 3.6,
  facade: 4.2,
}

function threadPositions(coords: number[][], fraction: number): Cartesian3[] | null {
  const flat: number[] = []
  for (const point of coords) {
    if (point.length < 2) continue
    const [lon, lat, agl] = point
    const ground = sampleDemHeightClamped(lon, lat) ?? 0
    const flight = Number.isFinite(agl) ? agl : 0
    flat.push(lon, lat, ground + flight * fraction)
  }
  if (flat.length < 6) return null
  return Cartesian3.fromDegreesArrayHeights(flat)
}

const ORDER: WindLevel[] = ['district', 'street', 'building', 'facade']

/**
 * How close the view is to what it is looking at, in metres.
 *
 * Camera height alone stays high on a shallow look, so a zoom toward a
 * building would never reach the next sheet. The globe cannot answer here:
 * the 3D terrain tileset is the floor and the globe is hidden while it shows,
 * so `globe.pick` returns nothing. Read the depth buffer first, then the
 * globe, then the ellipsoid, and only then fall back to camera height.
 */
export function windRange(viewer: Viewer): number {
  const camera = viewer.camera
  const height = camera.positionCartographic?.height
  const fallback = Number.isFinite(height) ? height : 2000
  const canvas = viewer.canvas
  if (!canvas?.clientWidth || !canvas.clientHeight) return fallback
  const pixel = new Cartesian2(canvas.clientWidth / 2, canvas.clientHeight / 2)
  const scene = viewer.scene
  try {
    if (scene.pickPositionSupported) {
      const picked = scene.pickPosition(pixel)
      if (picked) return Math.min(fallback, Cartesian3.distance(camera.positionWC, picked))
    }
  } catch {
    // No depth buffer on this device. Try the ground next.
  }
  try {
    const ray = camera.getPickRay(pixel)
    if (!ray) return fallback
    const onGlobe = scene.globe?.show ? scene.globe.pick(ray, scene) : undefined
    if (onGlobe) return Math.min(fallback, Cartesian3.distance(camera.positionWC, onGlobe))
    const onGround = camera.pickEllipsoid(pixel, Ellipsoid.WGS84)
    if (onGround) return Math.min(fallback, Cartesian3.distance(camera.positionWC, onGround))
  } catch {
    return fallback
  }
  return fallback
}

/**
 * Sheets to draw at this range. A closer view adds a sheet. It does not
 * remove the street threads already on screen.
 */
export function windLevels(rangeM: number, hasFacade = true): WindLevel[] {
  if (rangeM > 1200) return ['district']
  if (rangeM > 480) return ['street']
  if (!hasFacade || rangeM > 200) return ['street', 'building']
  return ['street', 'building', 'facade']
}

export interface WindLodHandle {
  show: (levels: WindLevel[]) => void
  recolor: (scale: number) => void
  dispose: () => void
  readonly key: string
}

const EMPTY: WindLodHandle = {
  show: () => undefined,
  recolor: () => undefined,
  dispose: () => undefined,
  key: '',
}

export function addWindLod(
  viewer: Viewer,
  picture: WindLayerPicture | null,
  speedScale = 1,
): WindLodHandle {
  if (!picture?.layers) return EMPTY
  const groups = new Map<WindLevel, Entity[]>()
  const painted: Array<{ entity: Entity; speed: number; level: WindLevel }> = []

  const placed: Array<{ entity: Entity; coords: number[][] }> = []
  for (const level of ORDER) {
    const entities: Entity[] = []
    const features = picture.layers[level]?.features ?? []
    for (const feature of features) {
      const coords = feature.geometry?.coordinates
      if (!coords || coords.length < 2) continue
      const speed = Number(feature.properties?.speedMps ?? 0)
      const positions = threadPositions(coords, 1)
      if (!positions) continue
      const entity = viewer.entities.add({
        name: `Wind ${level}`,
        show: false,
        polyline: {
          positions,
          width: WIDTH[level],
          clampToGround: false,
          arcType: ArcType.NONE,
          material: Color.fromCssColorString(speedColour(speed, speedScale)),
        },
      })
      entities.push(entity)
      painted.push({ entity, speed, level })
      placed.push({ entity, coords })
    }
    groups.set(level, entities)
  }

  let key = ''
  const repaint = () => {
    if (!viewer.isDestroyed()) viewer.scene.requestRender()
  }
  const show = (levels: WindLevel[]) => {
    key = levels.join(',')
    const visible = new Set(levels)
    for (const name of ORDER) {
      const on = visible.has(name)
      for (const entity of groups.get(name) ?? []) entity.show = on
    }
    repaint()
  }
  const recolor = (scale: number) => {
    for (const item of painted) {
      const graphic = item.entity.polyline
      if (!graphic) continue
      graphic.material = new ColorMaterialProperty(
        Color.fromCssColorString(speedColour(item.speed, scale)),
      )
    }
    repaint()
  }
  // The DEM may still be decoding when the run returns. A sample taken then is
  // zero, and the thread sits on the ellipsoid under the terrain.
  void whenDemReady().then(() => {
    if (viewer.isDestroyed()) return
    for (const item of placed) {
      const positions = threadPositions(item.coords, 1)
      const graphic = item.entity.polyline
      if (!positions || !graphic) continue
      graphic.positions = new ConstantProperty(positions)
    }
    repaint()
  })
  show(['district'])
  const timers = [window.setTimeout(repaint, 60), window.setTimeout(repaint, 280)]
  return {
    show,
    recolor,
    get key() {
      return key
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
