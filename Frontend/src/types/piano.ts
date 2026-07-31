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

export function isPianoSilenceResponse(response: PianoWebSocketResponse): response is PianoSilenceResponse {
  return 'silence' in response && response.silence === true
}
