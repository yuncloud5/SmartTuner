import { describe, expect, it } from 'vitest'
import { isPianoSilenceResponse, isPianoWebSocketResponse } from './piano'

const stableResult = {
  silence: false,
  signal_state: 'stable',
  stability: 1,
  sample_count: 3,
  frequency: 440,
  note: 'A4',
  midi_note: 69,
  target_frequency: 440,
  cents_error: 0,
}

describe('piano WebSocket response guards', () => {
  it('accepts success, silence, and error responses', () => {
    expect(isPianoWebSocketResponse(stableResult)).toBe(true)
    expect(isPianoWebSocketResponse({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    })).toBe(true)
    expect(isPianoWebSocketResponse({ error: 'backend unavailable' })).toBe(true)
  })

  it('rejects incomplete, non-finite, and semantically invalid results', () => {
    const silence = { silence: true, signal_state: 'silence', clear_display: true }
    expect(isPianoSilenceResponse(silence)).toBe(true)
    expect(isPianoSilenceResponse(stableResult)).toBe(false)
    expect(isPianoSilenceResponse({ silence: true })).toBe(false)
    expect(isPianoWebSocketResponse({ silence: false, signal_state: 'stable' })).toBe(false)
    expect(isPianoWebSocketResponse({ ...stableResult, frequency: Number.POSITIVE_INFINITY })).toBe(false)
    expect(isPianoWebSocketResponse({ ...stableResult, signal_state: 'silence' })).toBe(false)
    expect(isPianoWebSocketResponse({ ...stableResult, sample_count: -1 })).toBe(false)
    expect(isPianoWebSocketResponse(undefined)).toBe(false)
  })
})
