import { ChordStream } from './chordAnalyzer'
import { GuitarTunerStream, type LocalTuningResult } from './guitarTuner'
import type { ChordAnalysisResponse } from '@/types/chord'

export type GuitarMode = 'tuner' | 'chord'
export interface GuitarResults { tuner: LocalTuningResult; chord: ChordAnalysisResponse }
export type GuitarRequest =
  | { type: 'init'; mode: GuitarMode; sampleRate: number; notes: string[] }
  | { type: 'frame'; frame: Float32Array; reset: boolean }
export type GuitarResponse =
  | { type: 'results'; results: (LocalTuningResult | ChordAnalysisResponse)[] }
  | { type: 'error'; message: string }

const worker = self as unknown as {
  onmessage: (event: MessageEvent<GuitarRequest>) => void
  postMessage: (message: GuitarResponse) => void
}
let stream: GuitarTunerStream | ChordStream | null = null
let config: Extract<GuitarRequest, { type: 'init' }> | null = null

function initialize(): void {
  if (!config) throw new Error('本地吉他识别尚未初始化')
  stream = config.mode === 'tuner'
    ? new GuitarTunerStream(config.sampleRate, config.notes)
    : new ChordStream(config.sampleRate)
}

worker.onmessage = ({ data }) => {
  try {
    if (data.type === 'init') {
      config = data
      initialize()
      return
    }
    // 队列丢帧后不能拼接不连续的音频。
    if (data.reset) initialize()
    if (!stream) throw new Error('本地吉他识别尚未初始化')
    const results = stream instanceof GuitarTunerStream ? stream.push(data.frame) : stream.push(data.frame)
    worker.postMessage({ type: 'results', results })
  } catch (error) {
    worker.postMessage({ type: 'error', message: error instanceof Error ? error.message : '本地吉他识别失败' })
  }
}
