import { describe, expect, it } from 'vitest'
import { getPracticePreset, PRACTICE_PRESETS } from './presets'

describe('practice presets', () => {
  it('exports the three fixed strict-order presets', () => {
    expect(PRACTICE_PRESETS.map((preset) => preset.id)).toEqual([
      'four-chord-loop',
      'g-major-cadence',
      'a-minor-cadence',
    ])
    expect(getPracticePreset('four-chord-loop')?.targets).toEqual([
      'C_major', 'G_major', 'A_minor', 'F_major',
    ])
    expect(getPracticePreset('g-major-cadence')?.targets).toEqual([
      'G_major', 'C_major', 'D_major', 'G_major',
    ])
    expect(getPracticePreset('a-minor-cadence')?.targets).toEqual([
      'A_minor', 'D_minor', 'E_major', 'A_minor',
    ])
  })

  it('returns undefined for an unknown preset without exposing mutable data', () => {
    expect(getPracticePreset('unknown')).toBeUndefined()
    expect(Object.isFrozen(PRACTICE_PRESETS)).toBe(true)
    expect(Object.isFrozen(PRACTICE_PRESETS[0].targets)).toBe(true)
  })
})
