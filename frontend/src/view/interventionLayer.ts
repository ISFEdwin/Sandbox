/**
 * Intervention feature layer (spec §1.1 `view/interventionLayer.ts`).
 *
 * Discrete features get geometry; continuous fields get raster overlays
 * (ADR-032). Interventions are the discrete case, so they render straight from
 * the GeoJSON FeatureCollection with no coordinate conversion (CLAUDE.md
 * principle 2).
 */
import {
  Cartesian3,
  Cartographic,
  Color,
  ColorMaterialProperty,
  ConstantProperty,
  Entity,
  GeoJsonDataSource,
  HeightReference,
  Math as CesiumMath,
  type Viewer,
} from 'cesium'

import type { FeatureCollection } from '@/api/types'
import { sampleDemHeightClamped, whenDemReady } from './demProvider'

/**
 * Attach a FeatureCollection to a viewer. Returns a disposer.
 *
 * **The load is awaited, and the order is load-then-add.** Two things follow from
 * that, both learned the hard way:
 *
 * 1. `GeoJsonDataSource.load()` is async. Adding the source to the viewer first
 *    and loading afterwards does technically work, but it leaves the layer's
 *    contents to arrive whenever the network says so.
 * 2. With `requestRenderMode: true` — which this viewer sets — entities that
 *    appear asynchronously **never paint** until something asks for a frame.
 *    Loading and adding without a final `requestRender()` produced a layer that
 *    was present in the scene graph, reported 7 features in the panel, and drew
 *    absolutely nothing. Same class of bug as the raster overlays.
 *
 * So: load, add, request a frame. And surface a failure rather than swallowing
 * it, because a silently-empty layer looks exactly like a layer with no data.
 */
export interface InterventionLayerHandle {
  dispose: () => void
  /** Resolve a picked Cesium entity to its intervention id, or null. */
  interventionIdOf: (entity: unknown) => string | null
}

const EMPTY_HANDLE: InterventionLayerHandle = {
  dispose: () => undefined,
  interventionIdOf: () => null,
}

export async function addInterventions(
  viewer: Viewer,
  collection: FeatureCollection,
): Promise<InterventionLayerHandle> {
  // An empty FeatureCollection is a valid, renderable answer — nothing to do.
  if (!collection.features.length) return EMPTY_HANDLE

  const dataSource = new GeoJsonDataSource('interventions')
  try {
    await dataSource.load(collection as unknown as object, { clampToGround: true })
  } catch (err) {
    console.warn('[sandbox] interventions failed to load:', err)
    return EMPTY_HANDLE
  }

  // The DEM decode and the GeoJSON load are independent; wait for the raster so
  // every extrusion sits on sampled ground instead of ellipsoid zero.
  await whenDemReady()
  applyStyle(dataSource, sampleDemHeightClamped)

  if (viewer.isDestroyed()) return EMPTY_HANDLE
  await viewer.dataSources.add(dataSource)
  viewer.scene.requestRender()

  const owned = new WeakSet<object>()
  for (const entity of dataSource.entities.values) owned.add(entity)

  return {
    dispose: () => {
      if (!viewer.isDestroyed() && viewer.dataSources.contains(dataSource)) {
        viewer.dataSources.remove(dataSource, true)
      }
    },
    interventionIdOf: (entity) => {
      if (!entity || typeof entity !== 'object') return null
      if (!owned.has(entity as object)) return null
      // Feature's top-level `id` is set by GeoJsonDataSource onto entity.id as a
      // string. The backend also mirrors it into properties.id (ADR-027), so
      // either read is fine; the direct one is cheaper.
      const direct = (entity as { id?: unknown }).id
      if (typeof direct === 'string' && direct.length > 0) return direct
      const props = (entity as { properties?: { id?: { getValue?: () => unknown } } }).properties
      const fromProps = props?.id?.getValue?.()
      return typeof fromProps === 'string' && fromProps.length > 0 ? fromProps : null
    },
  }
}


interface StyleSpec {
  color?: string
  opacity?: number
  extrusionHeight?: number
}

/**
 * Apply each feature's `style` to the entity Cesium built from it.
 *
 * `style` is part of the spec's intervention contract (§4.2.3:
 * `{color, opacity, extrusionHeight}`), but it is a **project** property, not a
 * GeoJSON one, so `GeoJsonDataSource` carries it through untouched and renders
 * every feature in Cesium's default yellow. Reading it is what makes the field
 * real rather than decorative -- and it is also the only way a legend can mean
 * anything, since colour is how flood storage is told from tree planting.
 *
 * Unknown colour strings are ignored rather than thrown on: one bad feature
 * should not empty the whole layer.
 *
 * Exported (DESIGN §2.4) so the unpersisted draft layer (`proposalLayer.ts`)
 * styles a proposal with the *same* function as its confirmed twin -- the draft
 * differs only in the transform applied to `style` beforehand, never in how a
 * style becomes a Cesium material.
 */
export function applyStyle(
  dataSource: GeoJsonDataSource,
  sampleHeight: (lon: number, lat: number) => number | null = sampleDemHeightClamped,
): void {
  for (const entity of dataSource.entities.values) {
    const style = entity.properties?.style?.getValue() as StyleSpec | undefined
    if (!style) continue

    let colour: Color | undefined
    if (style.color) {
      const parsed = Color.fromCssColorString(style.color)
      // fromCssColorString returns undefined for an unparseable string rather
      // than throwing, so one bad colour cannot empty the layer.
      if (parsed) colour = parsed.withAlpha(style.opacity ?? 1)
    }

    if (colour) {
      // These are all Property-typed, hence the wrappers. Assigning the raw
      // Color typechecks against nothing useful and silently does nothing.
      if (entity.polygon) {
        entity.polygon.material = new ColorMaterialProperty(colour)
      }
      if (entity.polyline) {
        entity.polyline.material = new ColorMaterialProperty(colour)
      }
      if (entity.point) {
        entity.point.color = new ConstantProperty(colour)
      }
    }

    // Extrusion is set from absolute metres, so the polygon must NOT also be
    // clamped to ground -- otherwise the two offsets compound and the block
    // floats. The base is sampled from the DEM at the footprint ring so the
    // block sits on real ground (sampled minimum, like footprintLayer) rather
    // than at ellipsoid zero, where it would be buried under the 3-17 m site.
    // Polygons without an extrusion height stay clamped.
    const extrusion = style.extrusionHeight
    if (entity.polygon) {
      if (extrusion) {
        const base = baseHeight(entity, sampleHeight)
        entity.polygon.height = new ConstantProperty(base)
        entity.polygon.extrudedHeight = new ConstantProperty(base + extrusion)
        entity.polygon.heightReference = new ConstantProperty(
          HeightReference.NONE,
        )
      } else {
        entity.polygon.heightReference = new ConstantProperty(
          HeightReference.CLAMP_TO_GROUND,
        )
      }
    }
  }
}

/** Ground height at a polygon's outer ring: the sampled minimum, or 0 when the
 * DEM is not available or the entity carries no ring. Matches footprintLayer's
 * rule (min over vertices, clamped at the DEM edge) so sloped sites keep their
 * uphill corner at ground level. */
function baseHeight(
  entity: Entity,
  sampleHeight: (lon: number, lat: number) => number | null,
): number {
  const hierarchy = entity.polygon?.hierarchy?.getValue()
  const positions = hierarchy?.positions as Iterable<Cartesian3> | undefined
  if (!positions) return 0
  let base = Number.POSITIVE_INFINITY
  let any = false
  for (const p of positions) {
    const carto = Cartographic.fromCartesian(p)
    const z = sampleHeight(
      CesiumMath.toDegrees(carto.longitude),
      CesiumMath.toDegrees(carto.latitude),
    )
    if (z !== null) {
      any = true
      if (z < base) base = z
    }
  }
  return any ? base : 0
}
