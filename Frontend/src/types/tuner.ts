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

export function isSilenceResponse(
  response: WebSocketResponse
): response is SilenceResponse {
  return 'silence' in response && response.silence === true;
}
