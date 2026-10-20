export type PianoSignalState = 'stable' | 'unstable' | 'silence'

export interface PianoNoteResponse {
  silence: false
  signal_state: 'stable' | 'unstable'
  stability: number
  sample_count: number
  frequency: number
  note: string
  midi_note: number
  target_frequency: number
  cents_error: number
}

export interface PianoSilenceResponse {
  silence: true
  signal_state: 'silence'
  clear_display: boolean
}

export interface PianoErrorResponse {
  error: string
}

export type PianoWebSocketResponse = PianoNoteResponse | PianoSilenceResponse | PianoErrorResponse

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown, minimum = 0): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= minimum
}

function isPianoNoteResponse(value: Record<string, unknown>): boolean {
  return value.silence === false
    && (value.signal_state === 'stable' || value.signal_state === 'unstable')
    && isFiniteNumber(value.stability)
    && Number.isInteger(value.sample_count)
    && (value.sample_count as number) >= 0
    && isFiniteNumber(value.frequency)
    && typeof value.note === 'string'
    && value.note.length > 0
    && Number.isInteger(value.midi_note)
    && isFiniteNumber(value.target_frequency)
    && typeof value.cents_error === 'number'
    && Number.isFinite(value.cents_error)
}

/** Narrow untrusted JSON before it reaches the piano store. */
export function isPianoWebSocketResponse(value: unknown): value is PianoWebSocketResponse {
  if (!isRecord(value)) return false
  if ('error' in value) return typeof value.error === 'string' && value.error.length > 0
  if (value.silence === true) {
    return value.signal_state === 'silence' && typeof value.clear_display === 'boolean'
  }
  if (value.silence === false) return isPianoNoteResponse(value)
  return false
}

export function isPianoSilenceResponse(response: unknown): response is PianoSilenceResponse {
  return isRecord(response)
    && response.silence === true
    && response.signal_state === 'silence'
    && typeof response.clear_display === 'boolean'
}
