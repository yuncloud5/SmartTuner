export interface TuningResult {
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
  calibrating?: boolean;
}

export interface ErrorResponse {
  error: string;
}

export type WebSocketResponse = TuningResult | SilenceResponse | ErrorResponse;
