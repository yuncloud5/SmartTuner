export type ChordQuality = 'major' | 'minor'
export type ChordSignalState = 'stable' | 'unstable' | 'silence'

export interface ChordCandidateResponse {
  label: string
  root: string
  quality: ChordQuality
  similarity: number
  chord_tone_ratio: number
}

interface ChordAnalysisBase {
  signal_state: ChordSignalState
  stability: number
  sample_count: number
  clear_display: boolean
  confidence: number
  similarity: number
  margin: number
  chord_tone_ratio: number
  candidates: ChordCandidateResponse[]
  rejection_reason: string
  analysis_window_size: number
  analysis_time_ms: number
}

export interface ChordRecognizedResponse extends ChordAnalysisBase {
  recognized: true
  silence: false
  signal_state: 'stable' | 'unstable'
  label: string
  root: string
  quality: ChordQuality
  rejection_reason: ''
}

export interface ChordRejectedResponse extends ChordAnalysisBase {
  recognized: false
  silence: boolean
  signal_state: 'unstable' | 'silence'
  label: null
  root: null
  quality: null
}

export interface ChordErrorResponse {
  error: string
}

export type ChordAnalysisResponse = ChordRecognizedResponse | ChordRejectedResponse
export type ChordWebSocketResponse = ChordAnalysisResponse | ChordErrorResponse

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown, minimum = 0, maximum = 1): value is number {
  return typeof value === 'number'
    && Number.isFinite(value)
    && value >= minimum
    && value <= maximum
}

function isQuality(value: unknown): value is ChordQuality {
  return value === 'major' || value === 'minor'
}

function isCandidate(value: unknown): value is ChordCandidateResponse {
  return isRecord(value)
    && typeof value.label === 'string'
    && value.label.length > 0
    && typeof value.root === 'string'
    && value.root.length > 0
    && isQuality(value.quality)
    && isFiniteNumber(value.similarity)
    && isFiniteNumber(value.chord_tone_ratio)
}

/**
 * Narrow untrusted JSON before it reaches the Pinia store.
 *
 * TypeScript interfaces disappear at runtime, so a plain `as Response` cast
 * would let protocol drift silently corrupt UI state.  This guard also checks
 * cross-field rules such as stable implying recognized and non-silence.
 */
export function isChordWebSocketResponse(value: unknown): value is ChordWebSocketResponse {
  if (!isRecord(value)) return false
  if ('error' in value) return typeof value.error === 'string' && value.error.length > 0

  const state = value.signal_state
  const candidates = value.candidates
  if (
    (state !== 'stable' && state !== 'unstable' && state !== 'silence')
    || !isFiniteNumber(value.stability)
    || !Number.isInteger(value.sample_count)
    || (value.sample_count as number) < 0
    || (value.sample_count as number) > 5
    || typeof value.clear_display !== 'boolean'
    || !isFiniteNumber(value.confidence)
    || !isFiniteNumber(value.similarity)
    || !isFiniteNumber(value.margin)
    || !isFiniteNumber(value.chord_tone_ratio)
    || !Array.isArray(candidates)
    || !candidates.every(isCandidate)
    || typeof value.rejection_reason !== 'string'
    || !Number.isInteger(value.analysis_window_size)
    || (value.analysis_window_size as number) <= 0
    || !isFiniteNumber(value.analysis_time_ms, 0, Number.MAX_VALUE)
  ) return false

  if (value.recognized === true) {
    return value.silence === false
      && (state === 'stable' || state === 'unstable')
      && typeof value.label === 'string'
      && value.label.length > 0
      && typeof value.root === 'string'
      && value.root.length > 0
      && isQuality(value.quality)
      && value.rejection_reason === ''
      && candidates.length > 0
      && value.clear_display === false
  }

  if (value.recognized === false) {
    return typeof value.silence === 'boolean'
      && value.label === null
      && value.root === null
      && value.quality === null
      && value.rejection_reason.length > 0
      && (value.silence ? state === 'silence' : state === 'unstable')
  }
  return false
}
