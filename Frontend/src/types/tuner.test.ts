import { describe, expect, it } from 'vitest'
import { isSilenceResponse, isWebSocketResponse } from './tuner'

const stableResult = {
  silence: false,
  signal_state: 'stable',
  stability: 1,
  sample_count: 3,
  frequency: 82.41,
  note: 'E2',
  target_note: 'E2',
  target_frequency: 82.41,
  cents_error: 0,
  status: 'in_tune',
  string_index: 6,
  midi_note: 40,
}

describe('tuner WebSocket response guards', () => {
  it('accepts success, silence, and error responses', () => {
    expect(isWebSocketResponse(stableResult)).toBe(true)
    expect(isWebSocketResponse({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    })).toBe(true)
    expect(isWebSocketResponse({ error: 'backend unavailable' })).toBe(true)
  })

  it('identifies only an explicit silence response', () => {
    const silence = { silence: true, signal_state: 'silence', clear_display: true }
    expect(isSilenceResponse(silence)).toBe(true)
    expect(isSilenceResponse(stableResult)).toBe(false)
    expect(isSilenceResponse({ silence: true })).toBe(false)
  })

  it('rejects incomplete, non-finite, and semantically invalid results', () => {
    expect(isWebSocketResponse({ silence: false, signal_state: 'stable' })).toBe(false)
    expect(isWebSocketResponse({ ...stableResult, frequency: Number.NaN })).toBe(false)
    expect(isWebSocketResponse({ ...stableResult, signal_state: 'silence' })).toBe(false)
    expect(isWebSocketResponse({ ...stableResult, status: 'unknown' })).toBe(false)
    expect(isWebSocketResponse({ ...stableResult, sample_count: -1 })).toBe(false)
    expect(isWebSocketResponse(null)).toBe(false)
  })
})
