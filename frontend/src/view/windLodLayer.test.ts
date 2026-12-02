import { describe, expect, it, vi } from 'vitest'

import { windLevels, windRange } from './windLodLayer'
import type { Viewer } from 'cesium'
import { Cartesian3 } from 'cesium'

describe('wind level follows how close the view is', () => {
  it('keeps the district sheet when the camera is high', () => {
    expect(windLevels(2200)).toEqual(['district'])
    expect(windLevels(1201)).toEqual(['district'])
  })

  it('adds the closer sheets without dropping the street threads', () => {
    expect(windLevels(900)).toEqual(['street'])
    expect(windLevels(400)).toEqual(['street', 'building'])
    expect(windLevels(40)).toEqual(['street', 'building', 'facade'])
  })

  it('stays without the facade when the run has none', () => {
    expect(windLevels(40, false)).toEqual(['street', 'building'])
  })
})

function fakeViewer(options: {
  depth?: Cartesian3 | null
  globeHit?: Cartesian3 | null
  globeShown?: boolean
  ellipsoid?: Cartesian3 | null
  cameraHeight?: number
}) {
  const camera = {
    positionCartographic: { height: options.cameraHeight ?? 2000 },
    positionWC: Cartesian3.fromDegrees(113.99, 22.43, options.cameraHeight ?? 2000),
    getPickRay: vi.fn(() => ({})),
    pickEllipsoid: vi.fn(() => options.ellipsoid ?? null),
  }
  const scene = {
    pickPositionSupported: options.depth !== undefined,
    pickPosition: vi.fn(() => options.depth ?? null),
    globe: {
      show: options.globeShown ?? false,
      pick: vi.fn(() => options.globeHit ?? null),
    },
  }
  return {
    camera,
    scene,
    canvas: { clientWidth: 800, clientHeight: 600 },
    isDestroyed: () => false,
  } as unknown as Viewer
}

describe('wind range reads the floor the scene is drawn on', () => {
  it('uses the depth buffer, which is the only answer when the globe is hidden', () => {
    const viewer = fakeViewer({
      depth: Cartesian3.fromDegrees(113.99, 22.43, 0),
      globeShown: false,
      cameraHeight: 400,
    })
    expect(windRange(viewer)).toBeLessThan(500)
  })

  it('falls back to the globe when there is no depth buffer', () => {
    const viewer = fakeViewer({
      globeShown: true,
      globeHit: Cartesian3.fromDegrees(113.99, 22.43, 0),
      cameraHeight: 300,
    })
    expect(windRange(viewer)).toBeLessThan(400)
  })

  it('falls back to the ellipsoid when neither the buffer nor the globe answers', () => {
    const viewer = fakeViewer({
      globeShown: false,
      ellipsoid: Cartesian3.fromDegrees(113.99, 22.43, 0),
      cameraHeight: 250,
    })
    expect(windRange(viewer)).toBeLessThan(350)
  })

  it('falls back to camera height when nothing can be picked', () => {
    const viewer = fakeViewer({ globeShown: false, cameraHeight: 900 })
    expect(windRange(viewer)).toBe(900)
  })
})
