import { describe, expect, it } from 'vitest'

import {
  cutawayFeatureFrom,
  mergeCutaway,
  ringAreaM2,
} from './undersideReading'

function square(metres: number): number[][] {
  const lat = 22.436
  const dLon = metres / (111320 * Math.cos((lat * Math.PI) / 180))
  const dLat = metres / 110540
  const lon = 113.993
  return [
    [lon, lat],
    [lon + dLon, lat],
    [lon + dLon, lat + dLat],
    [lon, lat + dLat],
    [lon, lat],
  ]
}

describe('cutaway reading', () => {
  it('measures a 10 m square as about 100 m²', () => {
    expect(ringAreaM2(square(10))).toBeCloseTo(100, 0)
  })

  it('stores a tank as footprint times the stated depth', () => {
    const item = cutawayFeatureFrom({
      id: 'tank-1',
      interventionType: 'underground_tank',
      geometry: { type: 'Polygon', coordinates: [square(10)] },
      params: { storageDepthM: 2 },
    })
    expect(item).not.toBeNull()
    expect(item!.scored).toBe(true)
    expect(item!.buried).toBe(true)
    expect(item!.storeM3).toBeCloseTo(200, 0)
    expect(item!.depthM).toBe(2)
  })

  it('refuses a depth the engine would refuse, and claims no volume', () => {
    const item = cutawayFeatureFrom({
      id: 'tank-deep',
      interventionType: 'underground_tank',
      geometry: { type: 'Polygon', coordinates: [square(10)] },
      params: { storageDepthM: 40 },
    })
    expect(item!.scored).toBe(false)
    expect(item!.storeM3).toBeNull()
    expect(item!.depthRefused).toMatch(/40/)
  })

  it('draws drainage and does not score it', () => {
    const item = cutawayFeatureFrom({
      id: 'drain-1',
      interventionType: 'drainage',
      geometry: { type: 'LineString', coordinates: square(10).slice(0, 2) },
      params: {},
    })
    expect(item!.buried).toBe(true)
    expect(item!.scored).toBe(false)
    expect(item!.storeM3).toBeNull()
  })

  it('drops a row the user has taken off the run', () => {
    expect(
      cutawayFeatureFrom({
        id: 'off',
        interventionType: 'underground_tank',
        pinned: false,
        geometry: { type: 'Polygon', coordinates: [square(10)] },
        params: { storageDepthM: 2 },
      }),
    ).toBeNull()
  })

  it('lets a later copy of the same id replace the earlier one', () => {
    const first = cutawayFeatureFrom({
      id: 'same',
      interventionType: 'underground_tank',
      geometry: { type: 'Polygon', coordinates: [square(10)] },
      params: { storageDepthM: 2 },
    })!
    const second = cutawayFeatureFrom({
      id: 'same',
      interventionType: 'underground_tank',
      geometry: { type: 'Polygon', coordinates: [square(20)] },
      params: { storageDepthM: 2.5 },
    })!
    const merged = mergeCutaway([[first], [second]])
    expect(merged).toHaveLength(1)
    expect(merged[0].depthM).toBe(2.5)
  })
})
