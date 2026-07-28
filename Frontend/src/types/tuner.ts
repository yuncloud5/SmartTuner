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
  reason?: 'calibrating' | 'below_gate' | 'no_stable_pitch';
  input_rms?: number;
  gate_threshold?: number;
  pitch_diagnostic?: string | null;
}

export interface ErrorResponse {
  error: string;
}

export type WebSocketResponse = TuningResult | SilenceResponse | ErrorResponse;
