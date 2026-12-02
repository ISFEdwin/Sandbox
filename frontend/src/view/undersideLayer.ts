/**
 * The cutaway drawing.
 *
 * The camera stays above the ground. What changes is the lid: the city mesh,
 * the terrain mesh and the project models are hidden by the viewer, the globe
 * is made translucent, and the buried volumes are drawn below the footprints
 * they belong to.
 *
 * Depths are stretched and dropped so a 2 m tank can be told from the plan.
 * The stretch is a depiction. The metres on the label are the stated depth.
 */
import {
  BoundingSphere,
  Cartesian2,
  Cartesian3,
  Color,
  Entity,
  HeadingPitchRange,
  Math as CesiumMath,
  PolygonHierarchy,
  VerticalOrigin,
  type Viewer,
} from 'cesium'

import {
  CUTAWAY_DEPTH_SCALE,
  CUTAWAY_DRAIN_DRAW_M,
  CUTAWAY_DROP_M,
  formatMetres,
  type CutawayItem,
} from '@/undersideReading'
import { sampleDemHeightClamped } from './demProvider'

const TANK = '#1f6feb'
const DRAIN = '#e3b341'
const GHOST = 'rgba(220, 232, 226, 0.85)'
const GREEN = '#5cff9d'

function outlineColour(kind: string): string {
  if (kind === 'underground_tank') return '#7ee0ff'
  if (kind === 'drainage' || kind === 'drainage_alignment') return DRAIN
  if (kind === 'green_space' || kind === 'urban_green' || kind === 'flood_storage') return GREEN
  return GHOST
}

function volumeColour(kind: string): string {
  return kind === 'drainage' || kind === 'drainage_alignment' ? DRAIN : TANK
}

function drawDepth(item: CutawayItem): number | null {
  if (!item.buried) return null
  if (item.kind === 'underground_tank') return item.depthM
  return CUTAWAY_DRAIN_DRAW_M
}

function centroid(ring: number[][]): [number, number] {
  const end =
    ring.length > 1 && ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1]
      ? ring.length - 1
      : ring.length
  let lon = 0
  let lat = 0
  for (let i = 0; i < end; i += 1) {
    lon += ring[i][0]
    lat += ring[i][1]
  }
  return [lon / end, lat / end]
}

function groundAt(lon: number, lat: number): number {
  return sampleDemHeightClamped(lon, lat) ?? 0
}

function hierarchy(rings: number[][][]): PolygonHierarchy {
  const outer = rings[0].map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat))
  const holes = rings.slice(1).map((ring) => new PolygonHierarchy(ring.map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat))))
  return new PolygonHierarchy(outer, holes)
}

function labelText(item: CutawayItem): string {
  if (item.kind === 'underground_tank' && item.depthM !== null && item.storeM3 !== null) {
    return `${item.label}  ·  ${item.depthM.toFixed(1)} m  ·  ${formatMetres(item.storeM3, 'm³')}`
  }
  if (item.depthRefused) return `${item.label}  ·  depth not accepted`
  return `${item.label}  ·  not scored`
}

export interface CutawayHandle {
  dispose: () => void
  /** Frame the buried volumes. No-op when nothing was buried. */
  focus: () => void
}

export function setCutawayGlobe(viewer: Viewer, open: boolean): void {
  const translucency = viewer.scene.globe.translucency
  translucency.enabled = open
  translucency.frontFaceAlpha = open ? 0.2 : 1
  translucency.backFaceAlpha = open ? 0.55 : 1
  viewer.scene.globe.depthTestAgainstTerrain = false
}

export function addCutaway(viewer: Viewer, items: CutawayItem[]): CutawayHandle {
  const entities: Entity[] = []
  const focusPoints: Cartesian3[] = []

  for (const item of items) {
    const ring = item.rings[0]
    const anchor = ring ? centroid(ring) : item.line ? centroid(item.line) : null
    if (!anchor) continue
    const ground = groundAt(anchor[0], anchor[1])
    const depth = drawDepth(item)

    if (ring) {
      const positions = ring.map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat, ground + 0.6))
      entities.push(viewer.entities.add({
        polyline: {
          positions,
          width: item.buried ? 2 : 1.25,
          material: Color.fromCssColorString(outlineColour(item.kind)),
          clampToGround: false,
        },
      }))
    }

    if (item.buried && depth !== null && ring) {
      const top = ground - CUTAWAY_DROP_M
      const bottom = top - depth * CUTAWAY_DEPTH_SCALE
      entities.push(viewer.entities.add({
        polygon: {
          hierarchy: hierarchy(item.rings),
          height: bottom,
          extrudedHeight: top,
          material: Color.fromCssColorString(volumeColour(item.kind)).withAlpha(0.9),
          outline: true,
          outlineColor: Color.WHITE.withAlpha(0.35),
        },
        position: Cartesian3.fromDegrees(anchor[0], anchor[1], top + 3),
        label: {
          text: labelText(item),
          font: '12px ui-monospace, SFMono-Regular, Menlo, monospace',
          fillColor: Color.fromCssColorString('#dce8e2'),
          showBackground: true,
          backgroundColor: Color.fromCssColorString('#05080a').withAlpha(0.82),
          backgroundPadding: new Cartesian2(8, 5),
          verticalOrigin: VerticalOrigin.BOTTOM,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      }))
      focusPoints.push(Cartesian3.fromDegrees(anchor[0], anchor[1], (top + bottom) / 2))
    } else if (item.buried && item.line) {
      const top = ground - CUTAWAY_DROP_M
      const positions = item.line.map(([lon, lat]) => Cartesian3.fromDegrees(lon, lat, top))
      entities.push(viewer.entities.add({
        polyline: {
          positions,
          width: 6,
          material: Color.fromCssColorString(DRAIN).withAlpha(0.95),
          clampToGround: false,
        },
        position: Cartesian3.fromDegrees(anchor[0], anchor[1], top + 3),
        label: {
          text: labelText(item),
          font: '12px ui-monospace, SFMono-Regular, Menlo, monospace',
          fillColor: Color.fromCssColorString('#dce8e2'),
          showBackground: true,
          backgroundColor: Color.fromCssColorString('#05080a').withAlpha(0.82),
          backgroundPadding: new Cartesian2(8, 5),
          verticalOrigin: VerticalOrigin.BOTTOM,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      }))
      focusPoints.push(Cartesian3.fromDegrees(anchor[0], anchor[1], top))
    }
  }

  viewer.scene.requestRender()

  return {
    dispose() {
      if (viewer.isDestroyed()) return
      for (const entity of entities) viewer.entities.remove(entity)
      viewer.scene.requestRender()
    },
    focus() {
      if (viewer.isDestroyed() || focusPoints.length === 0) return
      const sphere = BoundingSphere.fromPoints(focusPoints)
      viewer.camera.flyToBoundingSphere(sphere, {
        offset: new HeadingPitchRange(
          viewer.camera.heading,
          CesiumMath.toRadians(-32),
          Math.max(sphere.radius * 5, 90),
        ),
        duration: 0.9,
      })
    },
  }
}
