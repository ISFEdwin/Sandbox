import { describe, expect, it } from 'vitest'

import { windLevel } from './windLodLayer'

describe('wind level follows the camera height', () => {
  it('keeps the district sheet when the camera is high', () => {
    expect(windLevel(2200)).toBe('district')
    expect(windLevel(1401)).toBe('district')
  })

  it('switches to the street sheet, then the building sheet', () => {
    expect(windLevel(900)).toBe('street')
    expect(windLevel(480)).toBe('building')
    expect(windLevel(120)).toBe('building')
  })
})
