import { create } from 'zustand'

/**
 * What the cutaway is allowed to say about a buried intervention.
 *
 * Pure on purpose: the viewer draws it and the panel reads it, and the two
 * have to agree about the metres. Area is a local shoelace. Store is that
 * area times the stated depth, which is the quantity the engine puts on a
 * tank cell. A depth the engine would refuse is not turned into a volume.
 *
 * Drainage is drawn and then left unscored. The model has no pipe capacity,
 * and a zero here would read as a measurement.
 */

export const CUTAWAY_DEPTH_SCALE = 7
export const CUTAWAY_DROP_M = 14

/** Depiction only. Drainage has no scored depth. */
export const CUTAWAY_DRAIN_DRAW_M = 1.2

const MIN_DEPTH_M = 0.05
const MAX_DEPTH_M = 10

const BURIED = new Set(['underground_tank', 'drainage', 'drainage_alignment'])
const SCORED_BURIED = new Set(['underground_tank'])

const LABELS: Record<string, string> = {
  underground_tank: 'Underground tank',
  drainage: 'Drainage',
  drainage_alignment: 'Drainage alignment',
  green_space: 'Green space',
  urban_green: 'Urban green',
  flood_storage: 'Flood storage',
  water_reservoir: 'Reservoir',
  permeable_paving: 'Permeable paving',
  road: 'Road',
  station_massing: 'Station massing',
  massing_height: 'Massing',
}

export interface CutawayItem {
  id: string
  kind: string
  label: string
  /** Outer ring first. Further rings are holes. */
  rings: number[][][]
  line: number[][] | null
  depthM: number | null
  /** Set when a depth was given and the engine would not accept it. */
  depthRefused: string | null
  areaM2: number
  /** Footprint times stated depth. Null when this kind is not a store. */
  storeM3: number | null
  buried: boolean
  scored: boolean
  basis: string | null
}

export function kindLabel(kind: string): string {
  return LABELS[kind] ?? kind.replace(/_/g, ' ')
}

export function depthIsAcceptable(value: number): boolean {
  return Number.isFinite(value) && value >= MIN_DEPTH_M && value <= MAX_DEPTH_M
}

/** Metres east and north of a local origin, then the shoelace. */
export function ringAreaM2(ring: number[][]): number {
  if (ring.length < 4) return 0
  const lat0 = ring[0][1]
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180)
  const ky = 110540
  let sum = 0
  for (let i = 0; i < ring.length - 1; i += 1) {
    const x1 = ring[i][0] * kx
    const y1 = ring[i][1] * ky
    const x2 = ring[i + 1][0] * kx
    const y2 = ring[i + 1][1] * ky
    sum += x1 * y2 - x2 * y1
  }
  return Math.abs(sum) / 2
}

function polygonAreaM2(rings: number[][][]): number {
  if (rings.length === 0) return 0
  let area = ringAreaM2(rings[0])
  for (let i = 1; i < rings.length; i += 1) area -= ringAreaM2(rings[i])
  return Math.max(0, area)
}

function isRing(value: unknown): value is number[][] {
  return (
    Array.isArray(value) &&
    value.length >= 2 &&
    value.every(
      (p) =>
        Array.isArray(p) &&
        p.length >= 2 &&
        typeof p[0] === 'number' &&
        typeof p[1] === 'number',
    )
  )
}

function ringsOf(geometry: unknown): { rings: number[][][]; line: number[][] | null } | null {
  if (!geometry || typeof geometry !== 'object') return null
  const g = geometry as { type?: string; coordinates?: unknown }
  if (g.type === 'Polygon' && Array.isArray(g.coordinates)) {
    const rings = g.coordinates.filter(isRing).filter((ring) => ring.length >= 4)
    if (rings.length === 0) return null
    return { rings, line: null }
  }
  if (g.type === 'LineString' && isRing(g.coordinates)) {
    return { rings: [], line: g.coordinates }
  }
  return null
}

function depthOf(params: Record<string, unknown> | undefined): {
  depthM: number | null
  depthRefused: string | null
} {
  const raw = params?.storageDepthM ?? params?.storage_depth_m
  if (raw === undefined || raw === null || raw === '') return { depthM: null, depthRefused: null }
  const depth = typeof raw === 'number' ? raw : Number(raw)
  if (!Number.isFinite(depth)) return { depthM: null, depthRefused: null }
  if (!depthIsAcceptable(depth)) {
    return {
      depthM: null,
      depthRefused: `${depth} m is outside the ${MIN_DEPTH_M}–${MAX_DEPTH_M} m range this model accepts`,
    }
  }
  return { depthM: depth, depthRefused: null }
}

interface LooseFeature {
  id?: string | null
  interventionType?: string
  geometry?: unknown
  params?: Record<string, unknown>
  pinned?: boolean
  properties?: {
    id?: string | null
    interventionType?: string
    intervention_type?: string
    params?: Record<string, unknown>
    pinned?: boolean
  }
}

/**
 * One feature, from either the staged sandbox or a plan collection.
 *
 * Unpinned rows are omitted: they are off the run, so the cutaway must not
 * draw them as if they were still in it.
 */
export function cutawayFeatureFrom(raw: LooseFeature): CutawayItem | null {
  if (raw.pinned === false || raw.properties?.pinned === false) return null
  const kind = raw.interventionType ?? raw.properties?.interventionType ?? raw.properties?.intervention_type
  if (!kind) return null
  const drawn = ringsOf(raw.geometry)
  if (!drawn) return null
  const params = raw.params ?? raw.properties?.params
  const { depthM, depthRefused } = depthOf(params)
  const buried = BURIED.has(kind)
  const scored = SCORED_BURIED.has(kind) && depthM !== null
  const areaM2 = polygonAreaM2(drawn.rings)
  const basis = typeof params?.basis === 'string' ? params.basis : null
  const id =
    (typeof raw.id === 'string' && raw.id) ||
    (typeof raw.properties?.id === 'string' && raw.properties.id) ||
    `${kind}:${drawn.rings[0]?.[0]?.join(',') ?? drawn.line?.[0]?.join(',') ?? 'x'}`
  return {
    id,
    kind,
    label: kindLabel(kind),
    rings: drawn.rings,
    line: drawn.line,
    depthM,
    depthRefused,
    areaM2,
    storeM3: scored ? areaM2 * (depthM as number) : null,
    buried,
    scored,
    basis,
  }
}

/** Later entries replace earlier ones with the same id. */
export function mergeCutaway(groups: CutawayItem[][]): CutawayItem[] {
  const byId = new Map<string, CutawayItem>()
  for (const group of groups) {
    for (const item of group) byId.set(item.id, item)
  }
  return [...byId.values()]
}

export function formatMetres(value: number, unit: string): string {
  const rounded = Math.abs(value) >= 100 ? Math.round(value) : Math.round(value * 10) / 10
  return `${rounded.toLocaleString('en-US')} ${unit}`
}

export function formatArea(areaM2: number): string {
  if (areaM2 >= 10000) return `${(areaM2 / 10000).toFixed(2)} ha`
  return `${Math.round(areaM2).toLocaleString('en-US')} m²`
}

interface CutawayState {
  features: CutawayItem[]
  setFeatures: (features: CutawayItem[]) => void
}

/** The features the cutaway is drawing. The viewer reads; the panel writes. */
export const useCutawayStore = create<CutawayState>((set) => ({
  features: [],
  setFeatures: (features) => set({ features }),
}))
