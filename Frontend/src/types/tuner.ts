export type SignalState = 'stable' | 'unstable' | 'silence'

export interface TuningResult {
  // 后端成功响应也显式携带 silence:false，用它与静音消息做可靠区分。
  silence: false;
  signal_state: 'stable' | 'unstable';
  stability: number;
  sample_count: number;
  frequency: number;
  note: string;
  target_note: string;
  target_frequency: number;
  cents_error: number;
  status: 'in_tune' | 'sharp' | 'flat';
  string_index?: number;
  midi_note: number;
}

export interface SilenceResponse {
  silence: true;
  signal_state: 'silence';
  // 短暂静音不会立即清除上一次稳定读数，避免拨弦间隙造成界面闪烁。
  clear_display: boolean;
}

export interface ErrorResponse {
  error: string;
}

export type WebSocketResponse = TuningResult | SilenceResponse | ErrorResponse;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown, minimum = 0): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= minimum
}

function isTuningResult(value: Record<string, unknown>): boolean {
  return value.silence === false
    && (value.signal_state === 'stable' || value.signal_state === 'unstable')
    && isFiniteNumber(value.stability)
    && Number.isInteger(value.sample_count)
    && (value.sample_count as number) >= 0
    && isFiniteNumber(value.frequency)
    && typeof value.note === 'string'
    && value.note.length > 0
    && typeof value.target_note === 'string'
    && value.target_note.length > 0
    && isFiniteNumber(value.target_frequency)
    && typeof value.cents_error === 'number'
    && Number.isFinite(value.cents_error)
    && (value.status === 'in_tune' || value.status === 'sharp' || value.status === 'flat')
    && (value.string_index === undefined || Number.isInteger(value.string_index))
    && Number.isInteger(value.midi_note)
}

function isErrorResponse(value: Record<string, unknown>): boolean {
  return typeof value.error === 'string' && value.error.length > 0
}

/** Narrow untrusted JSON before it reaches the tuning store. */
export function isWebSocketResponse(value: unknown): value is WebSocketResponse {
  if (!isRecord(value)) return false
  if ('error' in value) return isErrorResponse(value)
  if (value.silence === true) {
    return value.signal_state === 'silence' && typeof value.clear_display === 'boolean'
  }
  if (value.silence === false) return isTuningResult(value)
  return false
}

export function isSilenceResponse(response: unknown): response is SilenceResponse {
  return isRecord(response)
    && response.silence === true
    && response.signal_state === 'silence'
    && typeof response.clear_display === 'boolean'
}
