/**
 * Cesium `Viewer` container (spec §1.1 `view/SandboxViewer.tsx`).
 *
 * Narrow by design (CLAUDE.md: the rendering layer only "draws"): read state,
 * build providers, keep layers in sync, dispose. It never fetches.
 *
 * Disposal matters. Cesium holds WebGL contexts, workers and handlers that
 * React's unmount does not release, so a viewer left alive leaks on every
 * remount. StrictMode double-mounts in development, which is where that shows.
 */
import { useEffect, useMemo, useRef } from 'react'
import { create } from 'zustand'
import {
  Cartesian2,
  Cartesian3,
  Cartesian4,
  ClippingPlane,
  ClippingPlaneCollection,
  ClassificationType,
  Color,
  Entity,
  ImageMaterialProperty,
  ConstantProperty,
  LabelStyle,
  Math as CesiumMath,
  Matrix4,
  Model,
  NearFarScalar,
  Rectangle,
  Transforms,
  VerticalOrigin,
  Viewer,
  type ImageryLayer,
} from 'cesium'
import 'cesium/Build/Cesium/Widgets/widgets.css'

import { serverUrl } from '@/api/client'
import { usePlanStore } from '@/state/planStore'
import { useSceneStore } from '@/state/sceneStore'
import { addOnlineProps, type OnlinePropHandle } from './onlineProps'
import { add3DTileset, type TilesetHandle } from './tilesetLayer'
import { hk1980ToEcefMatrix } from './hk1980Transform'
import { addInterventions, type InterventionLayerHandle } from './interventionLayer'
import { addCorridor, type CorridorHandle } from './corridorLayer'
import { addOpenfoamStreamlines, type OpenfoamCollection } from './openfoamLayer'
import { addWindLod, windLevels, windRange, type WindLayerPicture, type WindLevel } from './windLodLayer'
import { addProposals, type ProposalLayerHandle } from './proposalLayer'
import { useSandboxStore } from '@/state/sandboxStore'
import { useCutawayStore } from '@/undersideReading'
import { publishHeading } from './cameraHeading'
import { demElevationRange, sampleDemHeight, whenDemReady } from './demProvider'
import {
  createBaseImageryLayer,
  createOverlayLayer,
  createTerrainProvider,
  polygonToRectangle,
} from './terrainLoader'
import {
  bindOrbitGestures,
  DEFAULT_HEADING_DEG,
  DEFAULT_PITCH_DEG,
  frameExtent,
  orbitBy,
  setSandboxInset,
  setSandboxPivot,
  tuneNavigation,
  zoomBy,
  type Extent,
} from './cameraRig'
import { applyViewMode, boundaryColour } from './viewModes'
import { addCutaway, setCutawayGlobe, type CutawayHandle } from './undersideLayer'
import booleanIntersects from '@turf/boolean-intersects'
import type { Feature, FeatureCollection, MultiPolygon, Polygon } from 'geojson'
import {
  collectIntersectingIds,
  createFootprintLayer,
  type BuildingProps,
  type FootprintLayerHandle,
} from './footprintLayer'

let propsHandle: OnlinePropHandle | null = null
let tilesetHandle: TilesetHandle | null = null
let terrainTilesetHandle: TilesetHandle | null = null
let footprintLayer: FootprintLayerHandle | null = null

/**
 * Every loaded planned-project model, keyed by project id.
 *
 * A Map rather than the single `mtrModel` slot this replaces: a slot can hold
 * one project, so a second modeled project would silently take the first one's
 * place. The marker is carried alongside because the two are added and removed
 * together -- leaking one without the other was a real risk with two separate
 * module-level `let`s.
 */
interface ProjectModelEntry {
  model: Model
  marker: Entity | null
}
const projectModels = new Map<string, ProjectModelEntry>()

function removeProjectModel(viewer: Viewer | null | undefined, entry: ProjectModelEntry): void {
  if (entry.model && !entry.model.isDestroyed()) viewer?.scene.primitives.remove(entry.model)
  if (entry.marker && viewer && !viewer.isDestroyed()) viewer.entities.remove(entry.marker)
}

/**
 * The 2.5D boxes each planned project stands on, keyed by project id and
 * recomputed with the 2.5D layer.
 *
 * Per project, not one set, because the boxes to hide are the union over
 * whichever projects are selected: with a single set, turning one of two
 * projects off would restore the other's boxes too. A module-level `Map` for the
 * same reason `footprintLayer` is a module-level `let` -- the footprint effect
 * and the selection effect are separate, and the second has to read what the
 * first computed.
 */
const projectHiddenIds = new Map<string, ReadonlySet<string>>()

/** The boxes to hide for a given selection: the union over the selected projects. */
function hiddenFor(selected: ReadonlySet<string>): ReadonlySet<string> {
  const out = new Set<string>()
  for (const projectId of selected) {
    const ids = projectHiddenIds.get(projectId)
    if (ids) for (const id of ids) out.add(id)
  }
  return out
}

const useProps = create<{ rev: number }>(() => ({ rev: 0 }))

/**
 * A viewer is only usable while it exists and has not been destroyed.
 *
 * React StrictMode mounts, unmounts and remounts every effect in development.
 * The create-effect's cleanup destroys the viewer, and the *other* effects'
 * cleanups then run against that destroyed instance -- `viewer.imageryLayers`
 * reaches `Viewer.scene`, which dereferences an internal that `destroy()` has
 * already released, and throws. Every touch of the viewer goes through here.
 */
function isLive(viewer: Viewer | null): viewer is Viewer {
  return viewer !== null && !viewer.isDestroyed()
}

/**
 * Fetch and decode an overlay PNG *before* Cesium is handed it.
 *
 * An `ImageMaterialProperty` given a URL string draws `Material.DefaultImageId`
 * — a 1x1 **white** pixel — until the image resolves. The material covers the
 * whole overlay rectangle, so every frame between the entity being added and the
 * texture arriving painted the study area solid white. With `requestRenderMode`
 * on, the scene then had no reason to draw again: the white stayed on screen
 * until the user happened to move the camera. That is the "the map went
 * completely white when the playhead loaded" report.
 *
 * `ImageMaterialProperty.image` also accepts an `HTMLImageElement`, so decoding
 * first and handing over the element means the first frame that contains the
 * entity already has the real texture. `null` is a failed fetch: the caller
 * leaves the previous frame up rather than painting white.
 *
 * ## Why the CORS attribute is mandatory here
 *
 * In the split deployment the PNGs come from the API's origin, not the page's,
 * so an `<img>` without `crossOrigin` is fetched in no-CORS mode: the image
 * *loads*, but its pixels are marked cross-origin. Cesium then uploads it with
 * `texImage2D`, which throws
 *
 *   SecurityError: The image element contains cross-origin data, and may not be
 *   loaded
 *
 * and the flood sheet's `getImageData` throws "The canvas has been tainted"
 * first. Worse, that throw aborts the overlay loop, so every overlay after the
 * wet grid silently never loads either. With `crossOrigin = 'anonymous'` the
 * request is a CORS request, the API's `Access-Control-Allow-Origin` lets it
 * through, and the pixels are readable.
 *
 * The same URL may already be in the browser cache from the old no-CORS load,
 * and Chrome will reuse that opaque response for a later CORS request (the
 * cached entry has no ACAO), so the first attempt can still fail after this
 * change ships. The retry below asks for a distinct cache key, which refetches
 * with CORS rather than inheriting the poisoned entry.
 */
function withCorsCacheKey(url: string): string {
  return `${url}${url.includes('?') ? '&' : '?'}cors=1`
}

function loadCrossOriginImage(url: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const image = new Image()
    image.crossOrigin = 'anonymous'
    // Both keep the decode off the frame that shows it.
    image.decoding = 'sync'
    image.onload = () => {
      // A CORS-clean load is not enough on its own: an opaque response that
      // slipped through the cache still yields an unreadable canvas. Prove the
      // pixels are readable here, where it can be reported as a failed layer,
      // rather than inside Cesium's render loop or a 2D context.
      try {
        const probe = document.createElement('canvas')
        probe.width = 1
        probe.height = 1
        const ctx = probe.getContext('2d')
        if (!ctx) {
          resolve(null)
          return
        }
        ctx.drawImage(image, 0, 0, 1, 1)
        ctx.getImageData(0, 0, 1, 1)
      } catch {
        resolve(null)
        return
      }
      if (typeof image.decode === 'function') {
        image.decode().then(() => resolve(image)).catch(() => resolve(image))
        return
      }
      resolve(image)
    }
    image.onerror = () => resolve(null)
    image.src = url
  })
}

async function decodeOverlayImage(url: string): Promise<HTMLImageElement | null> {
  const first = await loadCrossOriginImage(url)
  if (first) return first
  return loadCrossOriginImage(withCorsCacheKey(url))
}

/**
 * Turn the flood grid into a continuous sheet before Cesium drapes it.
 *
 * The wet-grid PNG is one texel per 5 m cell (`flow_rgba` in make_wetgrid).
 * Classification stretches that onto the terrain, so each cell becomes a hard
 * speck and the district reads as stipple. Upsampling and a short blur blend
 * neighbouring cells into a flow sheet. The blur is about two cells: enough to
 * lose the grid, not enough to move a channel across a street.
 *
 * Fully transparent texels (the building mask) have their colour cleared first.
 * A blur of a transparent pixel that still carries RGB bleeds that colour out
 * as a fringe.
 */
function fluentFloodSheet(
  image: HTMLImageElement,
): HTMLCanvasElement | HTMLImageElement | null {
  const scale = 4
  const src = document.createElement('canvas')
  src.width = image.naturalWidth || image.width
  src.height = image.naturalHeight || image.height
  if (src.width < 2 || src.height < 2) return image
  const srcCtx = src.getContext('2d', { willReadFrequently: true })
  if (!srcCtx) return image
  srcCtx.drawImage(image, 0, 0)
  let pixels: ImageData
  try {
    pixels = srcCtx.getImageData(0, 0, src.width, src.height)
  } catch {
    // A tainted canvas: the image arrived without usable CORS permission.
    // Returning the image would only move the failure into Cesium's texture
    // upload, so refuse the layer here and let the caller report it.
    return null
  }
  const data = pixels.data
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] === 0) {
      data[i] = 0
      data[i + 1] = 0
      data[i + 2] = 0
    }
  }
  srcCtx.putImageData(pixels, 0, 0)

  const sheet = document.createElement('canvas')
  sheet.width = src.width * scale
  sheet.height = src.height * scale
  const ctx = sheet.getContext('2d')
  if (!ctx) return image
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  ctx.filter = 'blur(8px)'
  ctx.drawImage(src, 0, 0, sheet.width, sheet.height)
  return sheet
}

/**
 * Records why an overlay is not on screen, so the panel can say "failed" rather
 * than leaving a switch that silently does nothing.
 */
/**
 * Every overlay the viewer drapes over the study area.
 *
 * `compareDiff` is here for the refs' keying, not for the `layers` toggles: the
 * comparison chips are its switch, so it never appears in `LayerVisibility`.
 */
type OverlayKey = 'wetGrid' | 'heatmap' | 'solvedSkin' | 'wind' | 'compareDiff'

/**
 * Whether this overlay should be on, read at the moment it is about to be drawn.
 *
 * `compareDiff` has no entry in `LayerVisibility` on purpose: the comparison
 * chips are its switch, and a second control for the same state is a second
 * truth that can disagree with the first.
 */
function layerWanted(key: OverlayKey): boolean {
  // The cutaway is reading volumes under the ground. A drape on the surface
  // would paint over the thing the switch just uncovered.
  if (!useSceneStore.getState().aboveGround) return false
  if (key === 'compareDiff') return true
  return useSceneStore.getState().layers[key]
}

function setOverlayStatus(key: OverlayKey, status: string): void {
  // The wind diagnostic has no pill in `ViewButtons`; its state is the panel's,
  // not the layer-pill store's. Guarded rather than widening the store with a
  // third key nothing reads.
  if (key === 'wind') return
  useOverlayStatus.setState((s) => ({ ...s, [key]: status }))
}

/** Overlay load status, keyed by layer. Read by the layer pills in `ViewButtons`. */
export const useOverlayStatus = create<Record<'wetGrid' | 'heatmap', string>>(() => ({
  wetGrid: 'idle',
  heatmap: 'idle',
}))

/** Camera actions, callable from `ViewButtons` without prop drilling. */
export const cameraControl: {
  /** Frame the bbox in 3D. The default, and what the app opens on. */
  flyToBbox: () => void
  /** Straight down. For reading the wet-grid and heatmap rasters. */
  topDown: () => void
  reset: () => void
  /** Orbit about whatever the camera is looking at. Degrees, relative. */
  orbit: (headingDeg: number, pitchDeg: number) => void
  /** Move towards (<1) or away from (>1) the subject. */
  zoom: (factor: number) => void
} = {
  flyToBbox: () => undefined,
  topDown: () => undefined,
  reset: () => undefined,
  orbit: () => undefined,
  zoom: () => undefined,
}

/**
 * Steps for the on-screen buttons and the keyboard.
 *
 * `ZOOM_STEP` is a distance multiplier per press, so lower is more aggressive: 0.8
 * moved the camera a fifth of the way per press, which on a 3 km district felt like
 * nothing happening. 0.55 is roughly a third per press, which is one press to make a
 * visible difference and about four to cross the whole district.
 */
const ORBIT_STEP_DEG = 12
const TILT_STEP_DEG = 8
const ZOOM_STEP = 0.55

/**
 * Panel width, in CSS pixels, occupied on the left of the canvas.
 *
 * A module-level value rather than a prop so `frameExtent` can shift the study
 * area out from behind the drawer without threading the panel's layout through
 * the camera code. `App` is the only writer.
 */
let panelInsetLeft = 0

export function setPanelInsetLeft(px: number): void {
  panelInsetLeft = px
  setSandboxInset(px)
}

export interface SandboxViewerProps {
  /** Leftover for callers that need to size the viewer; the canvas is 100%. */
  className?: string
}

export default function SandboxViewer({ className }: SandboxViewerProps = {}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const viewerRef = useRef<Viewer | null>(null)
  const baseRef = useRef<ImageryLayer | null>(null)
  // Each entry also records the URL its provider was built from: a live run
  // writes a new overlay PNG and hands the store a new URL, and a provider
  // built from the old URL would keep showing the old texture forever.
  // Overlays draped over the 3D tiles are entities, not imagery layers: an imagery layer
  // paints on the globe, which sits UNDER the tile meshes, so the overlay was hidden by
  // the very surface it describes. A classification rectangle is drawn on whatever
  // geometry is there, so it follows buildings and terrain and does not care how the
  // tile meshes were cleaned or decimated.
  const drapedRef = useRef<Record<OverlayKey, { id: string; url: string } | null>>({
    wetGrid: null,
    heatmap: null,
    solvedSkin: null,
    wind: null,
    compareDiff: null,
  })
  const overlaysRef = useRef<Record<OverlayKey, { layer: ImageryLayer; url: string } | null>>({
    wetGrid: null,
    heatmap: null,
    solvedSkin: null,
    wind: null,
    compareDiff: null,
  })
  const boundaryRef = useRef<string | null>(null)
  const corridorRef = useRef<CorridorHandle | null>(null)
  const windLodRef = useRef<ReturnType<typeof addWindLod> | null>(null)
  const windLayers = useSceneStore((s) => s.runResult?.windLayers ?? null)

  const windCorridor = useSceneStore((s) => s.windCorridor)
  const windFrom = useSceneStore((s) => s.windFrom)
  const windSpeedScale = useSceneStore((s) => s.windSpeedScale)
  const windDiagnosticUrl = useSceneStore((s) => s.windDiagnosticUrl)
  const compareDiffUrl = useSceneStore((s) => s.compareDiffUrl)

  const bbox = useSceneStore((s) => s.scene?.bbox ?? null)
  const terrainMeta = useSceneStore((s) => s.terrain)
  const sandboxFeatures = useSandboxStore((s) => s.features)
  // The sandbox as GeoJSON for the intervention layer. Memoised on the store's
  // array, which is replaced only when the staged plan is re-read.
  const sandboxCollection = useMemo(
    () => ({
      type: 'FeatureCollection' as const,
      features: sandboxFeatures.map((f) => ({
        type: 'Feature' as const,
        id: f.id,
        geometry: f.geometry,
        properties: {
          id: f.id,
          interventionType: f.interventionType,
          style: f.style,
          source: 'manual' as const,
          status: 'draft' as const,
          params: f.params,
        },
      })),
    }),
    [sandboxFeatures],
  )
  const proposals = usePlanStore((s) => s.proposals)
  const showInterventions = useSceneStore((s) => s.layers.interventions)
  const showProps = useSceneStore((s) => s.layers.props ?? true)
  const showRealBuildings = useSceneStore((s) => s.layers.realBuildings ?? true)
  const showMassing25d = useSceneStore((s) => s.layers.massing25d ?? false)
  const selectedPlanIds = usePlanStore((s) => s.selectedPlanIds)
  const plans = usePlanStore((s) => s.plans)
  /**
   * The ids of the planned projects that are currently on.
   *
   * Read from the run's selection rather than a layer flag, so a project is
   * visible exactly when the run scores it. Two sources of truth for "is it on"
   * is how the picture and the number come to disagree.
   *
   * The selection holds plan **uuids**, not project ids: `create_plan` mints a
   * uuid and the seeder tags the plan with `params.projectId`. Comparing the
   * selection against a project id directly never matches -- the first draft did
   * that, and the project showed as selected in the panel while nothing moved on
   * the map. Resolve through the plan list.
   *
   * Memoised so the set only changes identity when the selection does: the model
   * effect depends on it, and a fresh Set per render would reload every model.
   */
  const selectedProjectIds = useMemo(() => {
    const byPlan = new Map<string, string>()
    for (const p of plans) {
      const projectId = (p.params as { projectId?: string } | undefined)?.projectId
      if (projectId) byPlan.set(p.planId, projectId)
    }
    const out = new Set<string>()
    for (const planId of selectedPlanIds) {
      const projectId = byPlan.get(planId)
      if (projectId) out.add(projectId)
    }
    return out
  }, [plans, selectedPlanIds])
  /**
   * The same value, for the footprint effect to read without depending on it.
   *
   * Depending on the selection would tear the layer down and refetch the building
   * list on every project toggle, and the rebuild races the effect below that
   * applies the hidden set. The selection is applied by `setHiddenIds` instead,
   * which is what that method is for.
   */
  const selectedProjectIdsRef = useRef(selectedProjectIds)
  selectedProjectIdsRef.current = selectedProjectIds
  const setPlanProjectLoading = useSceneStore((s) => s.setPlanProjectLoading)
  const layers = useSceneStore((s) => s.layers)
  const viewMode = useSceneStore((s) => s.viewMode)
  const aboveGround = useSceneStore((s) => s.aboveGround)
  const cutawayFeatures = useCutawayStore((s) => s.features)

  // ---- create the viewer once -------------------------------------------
  useEffect(() => {
    const container = containerRef.current
    if (!container || viewerRef.current) return

    // baseLayer:false — base imagery is added explicitly from OpenStreetMap, so
    // no Cesium Ion token is ever required (ADR-033).
    const viewer = new Viewer(container, {
      baseLayer: false,
      baseLayerPicker: false,
      geocoder: false,
      homeButton: false,
      sceneModePicker: false,
      navigationHelpButton: false,
      animation: false,
      timeline: false,
      fullscreenButton: false,
      infoBox: false,
      selectionIndicator: false,
      requestRenderMode: true,
    })
    viewerRef.current = viewer

    // Dev-only handles on the live viewer and the two Cesium types needed to
    // rebuild the building fabric outside the app. They are what makes camera
    // behaviour and generated GLSL checkable from headless Chromium: the run
    // asserts on camera position after a pan, which is the only way to tell "the
    // drag moved the camera" from "the drag was swallowed and the view just
    // re-rendered", and the custom fabric only exists once Cesium has assembled it.
    if (import.meta.env.DEV) {
      const w = window as unknown as {
        __cesiumViewer?: Viewer
        __cesium?: { Color: typeof Color }
      }
      w.__cesiumViewer = viewer
      w.__cesium = { Color }
    }

    tuneNavigation(viewer)
    bindOrbitGestures(viewer)
    cameraControl.flyToBbox = () => flyTo(viewer, 'oblique')
    cameraControl.topDown = () => flyTo(viewer, 'nadir')
    // Reset = the opening oblique framing, not the scene's stored defaultCamera
    // (heading 0 / pitch -48 / 4,200 m): that one is a near-flat north view
    // that, with the slab's relief, reads as "the box disappeared". Re-framing
    // to the oblique view is what "reset framing" actually means here.
    cameraControl.reset = () => flyTo(viewer, 'oblique')
    cameraControl.orbit = (headingDeg, pitchDeg) => orbitBy(viewer, headingDeg, pitchDeg)
    cameraControl.zoom = (factor) => zoomBy(viewer, factor)

    // Publish the heading for the compass. `changed` fires only once the camera
    // has moved by `percentageChanged` of its view, so it is lowered from the 0.5
    // default: at 0.5 a slow rotation published nothing until it was far off.
    // `isLive` guards the callback because StrictMode can destroy the viewer
    // while a change event is still queued.
    viewer.camera.percentageChanged = 0.01
    const onCameraChanged = () => {
      if (!isLive(viewer)) return
      publishHeading(CesiumMath.toDegrees(viewer.camera.heading))
    }
    viewer.camera.changed.addEventListener(onCameraChanged)
    viewer.camera.moveEnd.addEventListener(onCameraChanged)

    return () => {
      viewer.camera.changed.removeEventListener(onCameraChanged)
      viewer.camera.moveEnd.removeEventListener(onCameraChanged)
      overlaysRef.current = { wetGrid: null, heatmap: null, solvedSkin: null, wind: null, compareDiff: null }
      drapedRef.current = { wetGrid: null, heatmap: null, solvedSkin: null, wind: null, compareDiff: null }
      baseRef.current = null
      boundaryRef.current = null
      viewerRef.current = null
      // destroy() releases the WebGL context, workers and imagery providers.
      if (!viewer.isDestroyed()) viewer.destroy()
    }
  }, [])

  // ---- terrain + base imagery -------------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || !terrainMeta) return

    let cancelled = false

    void createTerrainProvider(terrainMeta, bbox).then((binding) => {
      // The viewer may have been replaced (StrictMode remount) while the DEM
      // image was in flight; applying it to a dead viewer is the crash guarded
      // against by isLive().
      if (cancelled || !isLive(viewer)) return
      viewer.terrainProvider = binding.terrainProvider
      // Clip the globe to the study-area slab: only the sandbox shows, the
      // surrounding map is removed and the dark scene background reads as the
      // void the slab floats in. The slab's own floor is the base imagery,
      // which the view mode now keeps coloured (not desaturated) so the map
      // under the box reads as terrain. No walls: the clip is a hard vertical
      // cut at the bbox, with the terrain's own relief as the slab edge.
      clipGlobeToBBox(viewer, bbox)
      useSceneStore.setState((s) => ({
        scene: s.scene
          ? {
              ...s.scene,
              terrainIsReal: binding.terrainIsReal,
              terrainNote: binding.terrainNote,
            }
          : s.scene,
      }))
      // Re-frame once the terrain is real.
      //
      // The camera was fitted to the bbox while the surface was still flat, so
      // a study area with 141 m of relief leaves the camera *inside* a hill and
      // the globe renders black. Fitting again against the loaded terrain is the
      // fix, and it has to happen here rather than at init because the terrain
      // arrives asynchronously.
      if (binding.terrainIsReal) {
        flyTo(viewer, 'oblique', 0)
        viewer.scene.requestRender()
      }
      // Grounding is *not* done here. The real 3D Tiles buildings carry their
      // own heights; no procedural massing needs a DEM sample.
    })

    // When the 3D terrain tiles are present they are the map floor. Drawing the
    // flat OSM imagery on the globe underneath them z-fights with the mesh, so
    // the base layer is skipped and the globe is left as a dark, untextured
    // surface (it still carries the wet-grid / heat-map overlays and the
    // elevation used for grounding).
    const hasTerrainTiles = Boolean(terrainMeta.terrain3DUrl)
    const base = hasTerrainTiles ? null : createBaseImageryLayer(terrainMeta)
    if (base) viewer.imageryLayers.add(base)
    baseRef.current = base
    viewer.scene.globe.baseColor = hasTerrainTiles ? Color.fromCssColorString('#0b0f14') : Color.BLUE

    return () => {
      cancelled = true
      // Guarded: under StrictMode this cleanup can run after destroy().
      if (base && isLive(viewer) && viewer.imageryLayers.contains(base)) {
        viewer.imageryLayers.remove(base, false)
      }
      baseRef.current = null
    }
    // `bbox` is in the deps as well as `terrainMeta`: both change together when a
    // different scene is loaded, and the imagery has to be re-added against it.
  }, [terrainMeta, bbox])

  // ---- boundary outline --------------------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return
    const rectangle = polygonToRectangle(bbox)
    const outline = boundaryColour(viewMode).withAlpha(0.95)

    if (!rectangle) {
      if (boundaryRef.current) {
        const existing = viewer.entities.getById(boundaryRef.current)
        if (existing) viewer.entities.remove(existing)
        boundaryRef.current = null
      }
      return
    }
    if (boundaryRef.current) {
      const existing = viewer.entities.getById(boundaryRef.current)
      // Repainted rather than recreated, so switching mode does not drop the
      // outline and flash. Yellow reads on a photograph; cyan reads on the dark
      // globe, which is why it is mode-dependent at all.
      if (existing) {
        existing.show = layers.boundary
        if (existing.rectangle) {
          existing.rectangle.outlineColor = new ConstantProperty(outline)
        }
      }
      return
    }
    const id = viewer.entities.add({
      name: 'Study area boundary',
      rectangle: {
        coordinates: rectangle,
        // RectangleGraphics members are Property objects, not raw booleans.
        fill: new ConstantProperty(false),
        outline: new ConstantProperty(true),
        outlineColor: new ConstantProperty(outline),
        outlineWidth: new ConstantProperty(2),
      },
      show: layers.boundary,
    })
    boundaryRef.current = id.id
  }, [bbox, layers.boundary, viewMode])

  // ---- prevailing-wind channel -------------------------------------------
  //
  // With the 2.5D massing on, the channel is the OpenFOAM streamline file if
  // that solve has been written to disk. The geometric corridor is the
  // fallback, and it stays the drawing in the textured 3D mode, because that
  // mesh was not the obstacle field the solve used.
  //
  // Compare replaces the corridor object on every board refresh. While the
  // 2.5D threads are up, that replacement is the same solved file, so the
  // key stays put and a preset only recolors. Rebuilding here removed the
  // threads and the next frame often never painted them.
  const corridorKey = showMassing25d
    ? 'openfoam'
    : `${windCorridor?.coordinates?.length ?? 0}:${windCorridor?.coordinates?.[0]?.[0] ?? ''}`
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return

    corridorRef.current?.dispose()
    corridorRef.current = null
    // A run's own threads replace the stored channel. Both at once would
    // draw two winds.
    if (windLayers) {
      viewer.scene.requestRender()
      return
    }
    if (!layers.wind || !aboveGround) {
      viewer.scene.requestRender()
      return
    }

    let cancelled = false
    const drawGeometric = () => {
      const corridor = useSceneStore.getState().windCorridor
      if (cancelled || !isLive(viewerRef.current) || !corridor) return
      corridorRef.current = addCorridor(viewerRef.current, corridor)
    }

    if (!showMassing25d) {
      drawGeometric()
      return () => {
        cancelled = true
        corridorRef.current?.dispose()
        corridorRef.current = null
      }
    }

    void (async () => {
      await whenDemReady()
      if (cancelled || !isLive(viewerRef.current)) return
      try {
        const response = await fetch(serverUrl(`/static/openfoam/streamlines/${windFrom}.geojson`))
        if (!response.ok) {
          drawGeometric()
          return
        }
        const collection = (await response.json()) as OpenfoamCollection
        if (cancelled || !isLive(viewerRef.current)) return
        if (!collection.features?.length) {
          drawGeometric()
          return
        }
        corridorRef.current?.dispose()
        corridorRef.current = addOpenfoamStreamlines(
          viewerRef.current,
          collection,
          useSceneStore.getState().windSpeedScale,
          windFrom,
        )
      } catch {
        drawGeometric()
      }
    })()

    return () => {
      cancelled = true
      corridorRef.current?.dispose()
      corridorRef.current = null
    }
  }, [corridorKey, layers.wind, showMassing25d, windFrom, windLayers, aboveGround])

  // Threads from the last Run. The camera height picks the density.
  useEffect(() => {
    const viewer = viewerRef.current
    windLodRef.current?.dispose()
    windLodRef.current = null
    if (!isLive(viewer) || !aboveGround || !layers.wind || !windLayers?.layers) return

    const picture = windLayers as WindLayerPicture
    const handle = addWindLod(viewer, picture, useSceneStore.getState().windSpeedScale)
    windLodRef.current = handle
    const hasFacade = (picture.layers.facade?.features?.length ?? 0) > 0
    // Reading the depth buffer costs a GPU readback, so the per-frame check is
    // throttled. A zoom that ends still updates immediately through moveEnd.
    let lastCheck = 0
    const apply = (force = false) => {
      const live = viewerRef.current
      if (!isLive(live)) return
      const now = performance.now()
      if (!force && now - lastCheck < 150) return
      lastCheck = now
      const next = windLevels(windRange(live), hasFacade).join(',')
      if (windLodRef.current?.key !== next) windLodRef.current?.show(next.split(',') as WindLevel[])
    }
    apply(true)
    // setView from the zoom buttons moves the camera without a flight, and
    // with requestRenderMode the camera event can land before this listener
    // sees a frame. postRender runs on the frame the zoom asks for.
    const onPostRender = () => apply(false)
    const onMoveEnd = () => apply(true)
    viewer.scene.postRender.addEventListener(onPostRender)
    viewer.camera.moveEnd.addEventListener(onMoveEnd)
    return () => {
      viewer.scene.postRender.removeEventListener(onPostRender)
      viewer.camera.moveEnd.removeEventListener(onMoveEnd)
      windLodRef.current?.dispose()
      windLodRef.current = null
    }
  }, [windLayers, layers.wind, aboveGround])

  // A preset or a table change only recolors. Rebuilding the threads here
  // drops them, and with requestRenderMode the replacement often never paints.
  useEffect(() => {
    corridorRef.current?.recolor?.(windSpeedScale)
    windLodRef.current?.recolor?.(windSpeedScale)
  }, [windSpeedScale])

  // ---- the view mode -----------------------------------------------------
  //
  // Keyed on `terrainMeta` as well as the mode, because it dims the base imagery
  // layer, and that layer is created by the effect above. Ordering matters more
  // than the dependency: this is declared after it, so on a first paint the
  // layer already exists.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || !terrainMeta) return

    const dispose = applyViewMode(viewer, viewMode, {
      baseLayer: baseRef.current,
      rectangle: polygonToRectangle(terrainMeta.bbox),
    })
    return dispose
  }, [viewMode, terrainMeta])

  // ---- overlay layers follow the toggles --------------------------------
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || !terrainMeta) return
    const rectangle = polygonToRectangle(terrainMeta.bbox)
    if (!rectangle) return

    const wanted: Array<[OverlayKey, string | null | undefined, number]> = [
      ['wetGrid', terrainMeta.wetGridUrl, 0.75],
      ['heatmap', terrainMeta.heatmapUrl, 0.6],
      ['solvedSkin', terrainMeta.skinUrl, 0.85],
      ['wind', windDiagnosticUrl, 0.62],
      // The comparison diff has no entry in `layers`: it is shown whenever the
      // panel has set a URL and cleared when it sets null, because the chips
      // that choose it are the switch. A toggle in `layers` would be a second
      // control for the same state, and the two could disagree.
      ['compareDiff', compareDiffUrl, 0.7],
    ]

    let cancelled = false

    // Drop a layer without pulling its textures out from under a frame that is
    // still rendering them. `remove(layer, true)` destroys immediately, and when
    // a Run swaps overlays the destroy landed mid-render -- the scene then died
    // with "This object was destroyed" and the whole viewer went dark. Detach
    // now, destroy once the frames that could reference it have passed.
    const retireLayer = (layer: ImageryLayer) => {
      viewer.imageryLayers.remove(layer, false)
      setTimeout(() => {
        try {
          layer.destroy()
        } catch {
          // Already destroyed by a viewer teardown; nothing to do.
        }
      }, 2000)
    }

    const drape = Boolean(terrainMeta.terrain3DUrl || terrainMeta.buildings3DUrl || terrainMeta.buildings3dUrl)
    if (drape) {
      // Dropping the old entity before the new texture exists is what put white
      // on the map (see `decodeOverlayImage`). Swap in the other order: decode
      // the replacement, add it, and only then retire the previous entity. A
      // frame that lands mid-swap shows the old overlay, never a blank one.
      const applyDrape = async () => {
        for (const [key, url, alpha] of wanted) {
          if (cancelled) return
          const want = Boolean(url) && layerWanted(key)
          const current = drapedRef.current[key]
          if (!want) {
            if (current) {
              const entity = viewer.entities.getById(current.id)
              if (entity) viewer.entities.remove(entity)
              drapedRef.current[key] = null
            }
            continue
          }
          const urlFor = url as string
          if (current && current.url === urlFor) continue

          const decoded = await decodeOverlayImage(urlFor)
          if (cancelled) return
          if (!decoded) {
            setOverlayStatus(key, 'failed')
            continue
          }
          const image = key === 'wetGrid' ? fluentFloodSheet(decoded) : decoded
          if (!image) {
            setOverlayStatus(key, 'failed')
            continue
          }
          const live = viewerRef.current
          if (!isLive(live)) return
          // The store is the truth, not the closure: the user may have switched
          // the layer off while the image was decoding.
          if (!layerWanted(key)) continue

          const entity = live.entities.add({
            name: key === 'wetGrid' ? 'Precipitation flow'
              : key === 'heatmap' ? 'Heat map overlay'
              : key === 'solvedSkin' ? 'Solved skin'
              : 'Wind shelter diagnostic',
            rectangle: {
              coordinates: rectangle,
              material: new ImageMaterialProperty({
                image,
                transparent: true,
                color: Color.WHITE.withAlpha(Math.min(1, alpha + 0.2)),
              }),
              classificationType: ClassificationType.BOTH,
            },
          })
          const previous = drapedRef.current[key]
          drapedRef.current[key] = { id: entity.id, url: urlFor }
          if (previous) {
            const stale = live.entities.getById(previous.id)
            if (stale) live.entities.remove(stale)
          }
          setOverlayStatus(key, 'ready')
          live.scene.requestRender()
          // One more request after the swap. The texture upload for a freshly
          // created material can land after this frame, and with
          // `requestRenderMode` on nothing else would ask for another -- the
          // white default texture is exactly the state that then sticks.
          const repaint = live
          setTimeout(() => {
            if (isLive(repaint)) repaint.scene.requestRender()
          }, 150)
        }
      }
      void applyDrape()
      return () => {
        cancelled = true
      }
    }

    for (const [key, url, alpha] of wanted) {
      let existing = overlaysRef.current[key]
      if (existing && url && existing.url !== url) {
        // A run produced a new overlay: drop the stale provider so the new
        // PNG is fetched, not just re-shown.
        retireLayer(existing.layer)
        overlaysRef.current[key] = null
        existing = null
      }
      const shouldShow = layerWanted(key) && Boolean(url)
      // Narrowed here, not inside the async callback: TypeScript does not carry
      // the `Boolean(url)` check into a closure that runs later.
      const urlFor = url as string
      if (existing) {
        // Toggling visibility is cheap; rebuilding the provider re-downloads.
        existing.layer.show = shouldShow
        if (shouldShow && isLive(viewer)) viewer.scene.requestRender()
        continue
      }
      if (!shouldShow) continue

      // The provider resolves only once its image has loaded; see the note on
      // createOverlayLayer. Await it, then re-check that this viewer is still
      // the live one and that the layer is still wanted -- the user can toggle
      // off, or StrictMode can remount, while the PNG is in flight.
      void createOverlayLayer(url, rectangle, alpha)
        .then((layer) => {
          if (!layer || cancelled) return
          const live = viewerRef.current
          if (!isLive(live) || live !== viewer) return
          if (!layerWanted(key)) return
          live.imageryLayers.add(layer)
          overlaysRef.current[key] = { layer, url: urlFor }
          // requestRenderMode is on, so a layer whose texture finished loading
          // asynchronously will never paint until something asks for a frame.
          // This is the single most common reason an overlay silently does
          // nothing in Cesium.
          live.scene.requestRender()
          setOverlayStatus(key, 'ready')
        })
        .catch((err: unknown) => {
          console.warn(`[sandbox] ${key} overlay failed to load:`, err)
          setOverlayStatus(key, 'failed')
        })
    }

    return () => {
      cancelled = true
    }
  }, [layers, terrainMeta, windDiagnosticUrl, compareDiffUrl, aboveGround])

  // ---- initial camera placement -----------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return
    flyTo(viewer, 'oblique', 0)
    // Placement happens once per scene load, which is what keying on `bbox` means. The
    // original disable comment here was stale -- the rule does not fire on this effect --
    // and a directive that suppresses nothing is worse than none, because it reads as
    // a suppression that is still doing something.
  }, [bbox])

  // ---- keyboard orbit ------------------------------------------------------
  //
  // Arrow keys orbit and tilt, +/- zoom. Not a substitute for the mouse: it is here
  // because rotating the view is the one navigation action a trackpad does badly
  // (right-drag is a two-finger click on a Mac, and middle-drag is not available at
  // all), and because a keyboard route is the only one that works without a pointer.
  //
  // ## Which keys are left alone, and why it is not "anything in the panel"
  //
  // The rainfall and temperature controls are MUI sliders, and arrow keys are how a
  // slider is operated, so those must be spared. An earlier version guarded the whole
  // drawer instead, which was both too broad and wrong in a way nobody would have
  // reported: after clicking any camera button, focus sat on that button and the
  // arrow keys stopped orbiting until the user clicked the map. Buttons do not
  // consume arrow keys, so the guard names only what genuinely handles them —
  // text entry, sliders, and listboxes, where arrows move a selection.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return

    const onKeyDown = (event: KeyboardEvent) => {
      if (!isLive(viewer)) return
      if (event.metaKey || event.ctrlKey || event.altKey) return
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || target?.isContentEditable) return
      if (target?.closest('[role="slider"], [role="listbox"], [role="combobox"]')) return

      switch (event.key) {
        case 'ArrowLeft':
          orbitBy(viewer, -ORBIT_STEP_DEG, 0)
          break
        case 'ArrowRight':
          orbitBy(viewer, ORBIT_STEP_DEG, 0)
          break
        case 'ArrowUp':
          // Arrow up raises the view, which means pitching towards the horizon.
          // Pitch is negative-when-looking-down, so this adds to it.
          orbitBy(viewer, 0, TILT_STEP_DEG)
          break
        case 'ArrowDown':
          orbitBy(viewer, 0, -TILT_STEP_DEG)
          break
        case '+':
        case '=':
          zoomBy(viewer, ZOOM_STEP)
          break
        case '-':
        case '_':
          zoomBy(viewer, 1 / ZOOM_STEP)
          break
        // Home and 0 re-frame, T goes top-down. These are the two jumps that
        // arrows and +/- cannot reach, and they are what a lost user wants most.
        case 'Home':
        case '0':
          cameraControl.reset()
          break
        case 't':
        case 'T':
          cameraControl.topDown()
          break
        default:
          return
      }
      event.preventDefault()
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  // ---- ask for a frame when terrain and imagery finish --------------------
  //
  // `requestRenderMode` means nothing paints unless something requests a frame, and
  // imagery arriving from the network does not request one. The symptom is that
  // flying to a new zoom leaves the basemap blurry at the wrong level of detail
  // until some unrelated interaction happens to nudge a frame -- which reads as a
  // broken basemap rather than as a rendering-mode detail, and is most obvious on
  // exactly the interaction this view was built for.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return
    const globe = viewer.scene.globe
    const onTileLoad = () => {
      // Only once the queue has drained, so this is one render per settled batch
      // rather than one per tile.
      if (!viewer.isDestroyed() && globe.tilesLoaded) viewer.scene.requestRender()
    }
    globe.tileLoadProgressEvent.addEventListener(onTileLoad)
    return () => {
      if (!viewer.isDestroyed()) {
        globe.tileLoadProgressEvent.removeEventListener(onTileLoad)
      }
    }
  }, [])

  // ---- online 3D assets ---------------------------------------------------
  //
  // Loaded once, from GitHub raw, with no token and no proxy. Failure is
  // recorded rather than thrown so a dead asset URL cannot empty the scene, and
  // the loaded count is reported so a silent failure is still visible.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return

    let cancelled = false
    void addOnlineProps(viewer).then((handle) => {
      if (cancelled) {
        handle?.dispose()
        return
      }
      propsHandle = handle
      if (handle) {
        const propsVisible = useSceneStore.getState().aboveGround && useSceneStore.getState().layers.props
        for (const model of handle.models.values()) model.show = propsVisible
      }
      useProps.setState({ rev: useProps.getState().rev + 1 })
    })

    return () => {
      cancelled = true
      propsHandle?.dispose()
      propsHandle = null
    }
  }, [])

  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || !propsHandle) return
    for (const model of propsHandle.models.values()) model.show = showProps && aboveGround
    viewer.scene.requestRender()
  }, [showProps, aboveGround])

  // ---- 3D Tiles real buildings (6-NW-12D textured meshes) ----------------
  useEffect(() => {
    const viewer = viewerRef.current
    const url = terrainMeta?.buildings3DUrl ?? terrainMeta?.buildings3dUrl
    if (!isLive(viewer) || !url) {
      tilesetHandle = null
      return
    }

    let cancelled = false
    void add3DTileset(viewer, url, {
      modelMatrix: hk1980ToEcefMatrix(),
      // The city tileset has no coarse mesh: every leaf is a dense Draco
      // building, and the root tile (geometricError ~114) carries no content.
      // SSE must be *below* the root's error or Cesium considers the root
      // sufficient and never fetches children -- nothing renders. 8 keeps the
      // opening view on a handful of tiles and fetches leaves as they come
      // large on screen. loadSiblings must be true so buildings load across
      // the view, not just the tile under the camera centre.
      maximumScreenSpaceError: 8,
      loadSiblings: true,
      name: 'buildings',
    }).then((handle) => {
      if (cancelled || !handle) return
      tilesetHandle = handle
      // While the 2.5D switch is on, the footprint overlay replaces this layer.
      handle.tileset.show = showRealBuildings && !showMassing25d && useSceneStore.getState().aboveGround
      viewer.scene.requestRender()
    })

    return () => {
      cancelled = true
      tilesetHandle?.dispose()
      tilesetHandle = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [terrainMeta?.buildings3DUrl, terrainMeta?.buildings3dUrl])

  useEffect(() => {
    if (!tilesetHandle) return
    tilesetHandle.tileset.show = showRealBuildings && !showMassing25d && aboveGround
    viewerRef.current?.scene.requestRender()
  }, [showRealBuildings, showMassing25d, aboveGround])

  // ---- 3D Tiles terrain visual mesh (6-NW-12D terrain(TB)) ----------------
  // Loaded as a Primitive alongside the globe TerrainProvider.  The globe
  // provider stays as the clamping / elevation-sampling source; terrain(TB) is
  // the visual surface only.
  useEffect(() => {
    const viewer = viewerRef.current
    const url = terrainMeta?.terrain3DUrl
    if (!isLive(viewer) || !url) {
      terrainTilesetHandle = null
      return
    }

    let cancelled = false
    void add3DTileset(viewer, url, { modelMatrix: hk1980ToEcefMatrix(), maximumScreenSpaceError: 24, name: 'terrain' }).then((handle) => {
      if (cancelled || !handle) return
      terrainTilesetHandle = handle
      handle.tileset.show = useSceneStore.getState().aboveGround
      // Frame and orbit about the centre of the whole sandbox terrain, not the corner
      // or whatever the screen centre happens to hit. Re-frame now that it is known so
      // the default view is calibrated against the real tile extent.
      setSandboxPivot(handle.tileset.boundingSphere.center)
      flyTo(viewer, 'oblique', 0)
      viewer.scene.requestRender()
    })

    return () => {
      cancelled = true
      setSandboxPivot(null)
      terrainTilesetHandle?.dispose()
      terrainTilesetHandle = null
    }
  }, [terrainMeta?.terrain3DUrl])

  // ---- intervention features ---------------------------------------------
  //
  // The discrete half of ADR-032: interventions are geometry, not raster, so
  // they go in through GeoJsonDataSource and can be extruded. What is drawn is
  // the sandbox -- the staged plan's pinned rows, the same list the
  // Interventions panel shows and the run scores -- so a placed intervention
  // appears, and a deleted one disappears, in all three at once.
  //
  // Deleting is done from the Interventions panel, behind a confirmation. A
  // bare left click on the map used to delete whatever it hit, which turned
  // looking around near a feature into a destructive prompt.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer)) return

    let disposed = false
    let handle: InterventionLayerHandle | undefined

    void addInterventions(viewer, {
      type: 'FeatureCollection',
      features: showInterventions && aboveGround ? sandboxCollection.features : [],
    }).then((h) => {
      // The effect may have been torn down while the GeoJSON was in flight.
      if (disposed) {
        h.dispose()
        return
      }
      handle = h
    })

    return () => {
      disposed = true
      handle?.dispose()
    }
  }, [showInterventions, sandboxCollection, aboveGround])

  // ---- proposal draft preview (unconfirmed) -------------------------------
  //
  // DESIGN §2.4: while the confirm gate is open, each proposal is drawn as a
  // translucent, dashed draft block from `planStore.proposals`. On Apply or
  // Dismiss the store clears the list and this effect's cleanup disposes the
  // layer, so a dismissed draft disappears from the scene.
  //
  // Keyed on the array identity, which `setProposals`/`clearProposals` replace,
  // for the same reason the interventions effect is: an effect keyed on a
  // rebuild would tear the layer down on every unrelated re-render.
  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || proposals.length === 0 || !aboveGround) return

    let disposed = false
    let handle: ProposalLayerHandle | undefined
    void addProposals(viewer, proposals).then((h) => {
      // The gate may have been resolved while the GeoJSON was in flight.
      if (disposed) {
        h.dispose()
        return
      }
      handle = h
    })

    return () => {
      disposed = true
      handle?.dispose()
    }
  }, [proposals, aboveGround])

  // ---- Planned-project GLB models -----------------------------------------
  // One effect for every project the scene lists, not one per hardcoded id. The
  // list comes from the scene record (built server-side from
  // `data/projects/*.json`), so a second modeled project appears with no change
  // here -- that was the point of replacing the two singular URL fields.
  //
  // A project's model is shown iff its plan is in the run's selection, which is
  // the same source of truth the run uses. The models are held in a Map keyed by
  // project id; the previous single `mtrModel` slot could only ever hold one.
  useEffect(() => {
    const viewer = viewerRef.current
    const projects = (terrainMeta?.projects ?? []).filter((p) => p.modelUrl)
    if (!isLive(viewer)) return

    let cancelled = false
    const wanted = projects.filter((p) => selectedProjectIds.has(p.projectId))
    const wantedIds = new Set(wanted.map((p) => p.projectId))

    // Drop models for projects that are no longer selected.
    for (const [id, entry] of projectModels) {
      if (wantedIds.has(id)) continue
      removeProjectModel(viewer, entry)
      projectModels.delete(id)
    }
    if (!wanted.length) {
      viewer.scene.requestRender()
      return
    }

    setPlanProjectLoading(true)
    void whenDemReady().then(async () => {
      if (cancelled || !isLive(viewerRef.current)) return
      for (const project of wanted) {
        if (projectModels.has(project.projectId)) continue
        const origin = project.origin
        if (!origin) {
          console.error(`[projects] ${project.projectId} has no origin; cannot place its model`)
          continue
        }
        const [lon, lat] = origin
        const scale = project.scale ?? 1
        const terrainM = sampleDemHeight(lon, lat) ?? 11.3
        // The GLB has a baked -90° X rotation (Blender Y-up export convention).
        // After Cesium applies it, the visual base of the model aligns with the
        // ENU origin (Z=0 in local frame). Place the origin directly at terrain
        // height — no vertical offset needed.
        const labelH = terrainM + (0.45 + 0.48) * scale + 5
        try {
          const model = await Model.fromGltfAsync({
            url: project.modelUrl!,
            modelMatrix: Transforms.eastNorthUpToFixedFrame(
              Cartesian3.fromDegrees(lon, lat, terrainM),
            ),
            scale,
          })
          if (cancelled || !isLive(viewerRef.current)) { model.destroy(); return }
          const v = viewerRef.current!
          v.scene.primitives.add(model)
          const marker = project.label ? v.entities.add({
            position: Cartesian3.fromDegrees(lon, lat, labelH),
            label: {
              text: project.label,
              font: 'bold 14px sans-serif',
              style: LabelStyle.FILL_AND_OUTLINE,
              fillColor: Color.WHITE,
              outlineColor: Color.fromCssColorString('#0a2e1a'),
              outlineWidth: 3,
              verticalOrigin: VerticalOrigin.BOTTOM,
              pixelOffset: new Cartesian2(0, -10),
              scaleByDistance: new NearFarScalar(500, 1.0, 3000, 0.75),
              translucencyByDistance: new NearFarScalar(3000, 1.0, 8000, 0.0),
              showBackground: true,
              backgroundColor: Color.fromCssColorString('#0d4a2c').withAlpha(0.82),
              backgroundPadding: new Cartesian2(8, 5),
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
            point: {
              pixelSize: 14,
              color: Color.fromCssColorString('#5cff9d'),
              outlineColor: Color.fromCssColorString('#0a2e1a'),
              outlineWidth: 2,
              scaleByDistance: new NearFarScalar(300, 1.4, 5000, 0.6),
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
          }) : null
          const showModel = useSceneStore.getState().aboveGround
          model.show = showModel
          if (marker) marker.show = showModel
          projectModels.set(project.projectId, { model, marker })
          console.warn(`[projects] ${project.projectId} model loaded at ${lon}, ${lat}`)
        } catch (err) {
          // One project failing to load must not take the others with it.
          console.error(`[projects] ${project.projectId} model failed:`, err)
        }
      }
      if (cancelled || !isLive(viewerRef.current)) return
      viewerRef.current!.scene.requestRender()
      setPlanProjectLoading(false)
      void viewerRef.current!.camera.flyTo({
        destination: Cartesian3.fromDegrees(wanted[0].origin![0], wanted[0].origin![1] - 0.004, 360),
        orientation: {
          heading: CesiumMath.toRadians(0),
          pitch: CesiumMath.toRadians(-25),
          roll: 0,
        },
        duration: 2.0,
      })
    }).catch((err) => {
      setPlanProjectLoading(false)
      console.error('[projects] model load failed:', err)
    })

    return () => { cancelled = true }
  }, [terrainMeta?.projects, selectedProjectIds, setPlanProjectLoading])

  // Removing a project's model on unmount is the sibling of the load above, and
  // is deliberately its own effect: the load effect's cleanup only cancels an
  // in-flight fetch, so a viewer teardown would otherwise leave its models and
  // markers in the destroyed scene.
  useEffect(() => () => {
    const viewer = viewerRef.current
    for (const entry of projectModels.values()) removeProjectModel(viewer, entry)
    projectModels.clear()
  }, [])

  // ---- 2.5D footprint overlay ---------------------------------------------
  // Draw the city as 2.5D white massing in place of the textured 3D Tiles.
  //
  // This is the building *style* and nothing else: whether a planned project is
  // present is a separate question, answered by the run's selection. The set of
  // boxes each project covers is computed here because it needs the building
  // list, and kept per project in `projectHiddenIds` for the effect below to
  // apply.
  useEffect(() => {
    const viewer = viewerRef.current
    const buildingsUrl = terrainMeta?.buildingsUrl
    const withFootprint = (terrainMeta?.projects ?? []).filter((p) => p.footprintUrl)
    if (!isLive(viewer) || !showMassing25d || !buildingsUrl) {
      footprintLayer?.destroy()
      footprintLayer = null
      projectHiddenIds.clear()
      return
    }

    let cancelled = false
    void (async () => {
      try {
        // DEM must be ready before createFootprintLayer samples ground heights
        // for each footprint, otherwise every box sinks into the terrain.
        await whenDemReady()
        if (cancelled || !isLive(viewerRef.current)) return
        const [buildings, footprints] = await Promise.all([
          fetch(buildingsUrl).then((r) => r.json() as Promise<FeatureCollection<Polygon | MultiPolygon, BuildingProps>>),
          Promise.all(withFootprint.map(async (p) => ({
            projectId: p.projectId,
            footprint: await fetch(p.footprintUrl!).then((r) => r.json() as Promise<Feature<Polygon> | Polygon>),
          }))),
        ])
        if (cancelled || !isLive(viewerRef.current)) return
        projectHiddenIds.clear()
        for (const { projectId, footprint } of footprints) {
          projectHiddenIds.set(projectId, collectIntersectingIds(buildings, footprint, (a, b) =>
            booleanIntersects(a as never, b as never),
          ))
        }
        footprintLayer?.destroy()
        // Built with the selected projects' boxes already hidden, so the layer is
        // never briefly wrong. Read through the ref: the selection is deliberately
        // NOT a dependency of this effect (see below), so the closed-over value
        // would be stale.
        footprintLayer = createFootprintLayer(
          viewerRef.current,
          buildings,
          hiddenFor(selectedProjectIdsRef.current),
        )
        footprintLayer.setShown(useSceneStore.getState().aboveGround)
        console.warn(
          `[projects] 2.5D overlay: ${footprintLayer.size} boxes, footprints for ${projectHiddenIds.size} project(s)`,
        )
      } catch (err) {
        console.error('[projects] 2.5D overlay failed:', err)
      }
    })()

    return () => {
      cancelled = true
      footprintLayer?.destroy()
      footprintLayer = null
    }
  }, [showMassing25d, terrainMeta?.buildingsUrl, terrainMeta?.projects])

  // Hide the boxes the selected projects stand on -- only while those projects
  // are actually on. With a project off there is nothing to replace its boxes
  // with, and a hole in the massing reads as missing data rather than a design
  // choice. The visible set is the UNION over every selected project, so two
  // projects each hide their own boxes and turning one off restores only its own.
  //
  // A separate effect rather than a rebuild: `setHiddenIds` toggles 390 entities
  // in place, where recreating the layer would tear down and refetch.
  useEffect(() => {
    footprintLayer?.setHiddenIds(hiddenFor(selectedProjectIds))
    viewerRef.current?.scene.requestRender()
  }, [selectedProjectIds])

  // The lid. Meshes and models hide; the globe goes translucent. The camera
  // clamp is left alone — this is not a trip under the terrain.
  const cutawayFramed = useRef(false)
  useEffect(() => {
    for (const entry of projectModels.values()) {
      entry.model.show = aboveGround
      if (entry.marker) entry.marker.show = aboveGround
    }
    footprintLayer?.setShown(aboveGround)
    if (terrainTilesetHandle) terrainTilesetHandle.tileset.show = aboveGround
    const viewer = viewerRef.current
    if (!isLive(viewer)) return
    setCutawayGlobe(viewer, !aboveGround)
    if (aboveGround) cutawayFramed.current = false
    viewer.scene.requestRender()
  }, [aboveGround])

  useEffect(() => {
    const viewer = viewerRef.current
    if (!isLive(viewer) || aboveGround) return

    let disposed = false
    let handle: CutawayHandle | undefined
    void whenDemReady().then(() => {
      if (disposed || !isLive(viewerRef.current)) return
      handle = addCutaway(viewerRef.current!, cutawayFeatures)
      if (!cutawayFramed.current && cutawayFeatures.some((item) => item.buried)) {
        handle.focus()
        cutawayFramed.current = true
      }
    })
    return () => {
      disposed = true
      handle?.dispose()
    }
  }, [aboveGround, cutawayFeatures])

  return <div ref={containerRef} className={className ?? 'absolute inset-0 z-0'} />
}

/** Which of the three framings a camera button asked for. */
type Frame = 'oblique' | 'nadir' | 'scene'

/**
 * Put the camera somewhere deliberate.
 *
 * `'nadir'` is the only mode that still frames by handing Cesium a `Rectangle`,
 * and it is kept as an explicit button rather than as the default because a
 * rectangle has no orientation: Cesium can only ever fit it from directly
 * overhead. That is correct for reading a raster and wrong for a city, so the
 * app opens in `'oblique'` and the flat view is something the user chooses on
 * purpose. See `cameraRig.ts`.
 */
function flyTo(viewer: Viewer, frame: Frame, duration = 1.2): void {
  if (!isLive(viewer)) return
  const store = useSceneStore.getState()
  const scene = store.scene
  if (!scene) return

  const rectangle = polygonToRectangle(scene.bbox)

  if (frame !== 'scene' && rectangle) {
    // The DEM's own relief, read rather than typed: it decides how much vertical
    // extent the frame has to keep, and a hard-coded 141 m would be a constant
    // that goes stale the next time the DEM is re-fetched over another bbox.
    const relief = demElevationRange()
    frameExtent(viewer, extentOf(rectangle), {
      insetLeft: panelInsetLeft,
      reliefM: relief ? Math.max(relief.max, 0) : 0,
      pitchDeg: frame === 'nadir' ? -90 : DEFAULT_PITCH_DEG,
      headingDeg: DEFAULT_HEADING_DEG,
      duration,
    })
    return
  }

  const lon = scene.defaultCamera.longitude ?? scene.center.coordinates[0]
  const lat = scene.defaultCamera.latitude ?? scene.center.coordinates[1]
  viewer.camera.flyTo({
    destination: Cartesian3.fromDegrees(lon, lat, Math.max(scene.defaultCamera.height, 100)),
    orientation: {
      heading: scene.defaultCamera.heading,
      pitch: scene.defaultCamera.pitch,
      roll: 0,
    },
    duration,
  })
}

/** `Rectangle` in radians to the degrees `cameraRig` works in. */
function extentOf(rectangle: Rectangle): Extent {
  return {
    west: CesiumMath.toDegrees(rectangle.west),
    south: CesiumMath.toDegrees(rectangle.south),
    east: CesiumMath.toDegrees(rectangle.east),
    north: CesiumMath.toDegrees(rectangle.north),
  }
}

/**
 * Clip the globe to the study-area bbox — the floating sandbox slab.
 *
 * Four vertical planes, one per bbox edge, with **outward** normals (pointing
 * away from the area). `unionClippingRegions: true` means a point on the
 * positive side of any plane is clipped, so everything outside the box is
 * removed and the inside stays — the slab you see, with the terrain's own cut
 * face as the slab edge.
 *
 * The surrounding globe is gone (dark void), which is the point: the slab
 * floats. The floor of the slab is the base imagery, kept coloured by the
 * view mode. For a ~2 km study area the curvature is negligible, so flat
 * planes at the edge midpoints are within a metre of the true geodesic edge.
 */
function clipGlobeToBBox(viewer: Viewer, bbox: { type: 'Polygon'; coordinates: number[][][] } | null): void {
  if (!isLive(viewer) || !bbox) return
  const ring = bbox.coordinates[0]
  if (!ring || ring.length < 4) return
  // The ring is [[w,s],[e,s],[e,n],[w,n],[w,s]].
  const w = ring[0][0]
  const s = ring[0][1]
  const e = ring[2][0]
  const n = ring[2][1]
  const midLon = (w + e) / 2
  const midLat = (s + n) / 2

  const planes: ClippingPlane[] = []
  const add = (lon: number, lat: number, dir: 'east' | 'west' | 'north' | 'south') => {
    const origin = Cartesian3.fromDegrees(lon, lat)
    const frame = Transforms.eastNorthUpToFixedFrame(origin)
    const east4 = Matrix4.getColumn(frame, 0, new Cartesian4())
    const north4 = Matrix4.getColumn(frame, 1, new Cartesian4())
    const east = new Cartesian3(east4.x, east4.y, east4.z)
    const north = new Cartesian3(north4.x, north4.y, north4.z)
    let normal: Cartesian3
    if (dir === 'east') normal = east
    else if (dir === 'west') normal = Cartesian3.negate(east, new Cartesian3())
    else if (dir === 'north') normal = north
    else normal = Cartesian3.negate(north, new Cartesian3())
    const distance = -Cartesian3.dot(normal, origin)
    planes.push(new ClippingPlane(normal, distance))
  }
  // Normals point INWARD. This is read off Cesium's own shader, not guessed:
  // `clippingFunctionUnion` discards a fragment when
  // `dot(normal, position) + distance <= 0`, so the half-space the normal
  // points *towards* is the one that survives. Outward normals -- the
  // intuitive reading -- put every point behind at least one plane, so the
  // entire globe vanished, including the map floor under the slab. That was
  // the black void the slab used to sit in.
  add(w, midLat, 'east') // west edge, inward = east
  add(e, midLat, 'west') // east edge, inward = west
  add(midLon, s, 'north') // south edge, inward = north
  add(midLon, n, 'south') // north edge, inward = south

  const globe = viewer.scene.globe
  const previous = globe.clippingPlanes
  // Deferred for the same reason `retireLayer` is: destroying the previous
  // collection while the frame that sampled it is still in flight killed the
  // render loop with "This object was destroyed".
  if (previous && !previous.isDestroyed()) {
    setTimeout(() => {
      try {
        previous.destroy()
      } catch {
        // Viewer torn down in the meantime.
      }
    }, 2000)
  }

  globe.clippingPlanes = new ClippingPlaneCollection({
    planes,
    unionClippingRegions: true,
    enabled: true,
    edgeWidth: 1.5,
    edgeColor: Color.fromCssColorString('#0a1410'),
  })
  viewer.scene.requestRender()
}
