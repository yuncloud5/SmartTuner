export interface TuningResult {
  // 后端成功响应也显式携带 silence:false，用它与静音消息做可靠区分。
  silence: false;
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
