import { fft } from '@/audio/piano/fft'
import type { ChordAnalysisResponse, ChordCandidateResponse, ChordQuality } from '@/types/chord'
import { WindowStream } from './windowStream'

const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
const INTERVALS: Record<ChordQuality, readonly number[]> = { major: [0, 4, 7], minor: [0, 3, 7] }

export function chordWindowSize(rate: number): number {
  if (!Number.isFinite(rate) || rate < 8000 || rate > 192000) throw new Error('无效的和弦采样率')
  return Math.ceil(Math.max(4096, Math.ceil(rate * 0.256)) / 1024) * 1024
}

/** Hann 窗 STFT 的谱峰按音级累加，得到十二维 Chroma。 */
export function extractChroma(window: Float32Array, rate: number): number[] {
  const size = chordWindowSize(rate)
  if (window.length < size) throw new Error('和弦分析窗口不足')
  // 尽量保留低音分辨率，尤其是相邻的吉他低音组成音。
  const n = 2 ** Math.floor(Math.log2(size))
  const real = new Float64Array(n)
  const imaginary = new Float64Array(n)
  const hann = Float64Array.from({ length: n }, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / (n - 1)))
  const frames: number[][] = []
  for (let start = window.length - size; start + n <= window.length; start += n / 4) {
    for (let i = 0; i < n; i++) real[i] = window[start + i] * hann[i]
    imaginary.fill(0)
    fft(real, imaginary)
    const magnitude = new Float64Array(n / 2 + 1)
    let peak = 0
    for (let i = 1; i < magnitude.length; i++) {
      magnitude[i] = Math.hypot(real[i], imaginary[i])
      peak = Math.max(peak, magnitude[i])
    }
    const chroma = Array<number>(12).fill(0)
    // 谱峰插值减少 FFT 栅格偏差，弱峰过滤降低旁瓣影响。
    for (let i = 2; i < magnitude.length - 1; i++) {
      if (magnitude[i] < peak * 0.08 || magnitude[i] <= magnitude[i - 1] || magnitude[i] < magnitude[i + 1]) continue
      const left = Math.log(magnitude[i - 1] + 1e-12)
      const center = Math.log(magnitude[i] + 1e-12)
      const right = Math.log(magnitude[i + 1] + 1e-12)
      const denominator = left - 2 * center + right
      const delta = denominator === 0 ? 0 : Math.max(-0.5, Math.min(0.5, 0.5 * (left - right) / denominator))
      const frequency = (i + delta) * rate / n
      if (frequency < 65 || frequency > 2200) continue
      const midi = Math.round(69 + 12 * Math.log2(frequency / 440))
      chroma[((midi % 12) + 12) % 12] += magnitude[i] ** 2
    }
    frames.push(chroma)
  }
  // 各音级取跨帧中位数，减少瞬时噪声。
  return Array.from({ length: 12 }, (_, pc) => {
    const values = frames.map(frame => frame[pc]).sort((a, b) => a - b)
    const mid = Math.floor(values.length / 2)
    return values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2
  })
}

export function classifyChroma(chroma: number[]): ChordAnalysisResponse {
  const base = {
    signal_state: 'unstable' as const, stability: 0, sample_count: 0, clear_display: false,
    confidence: 0, similarity: 0, margin: 0, chord_tone_ratio: 0,
    candidates: [] as ChordCandidateResponse[], analysis_window_size: 1, analysis_time_ms: 0,
  }
  const reject = (reason: string): ChordAnalysisResponse => ({
    ...base, recognized: false, silence: reason === 'silence',
    signal_state: reason === 'silence' ? 'silence' : 'unstable',
    label: null, root: null, quality: null, rejection_reason: reason,
  })
  if (chroma.length !== 12 || chroma.some(value => !Number.isFinite(value) || value < 0)) return reject('low_spectral_energy')
  const norm = Math.hypot(...chroma)
  if (norm <= 1e-12) return reject('low_spectral_energy')
  const values = chroma.map(value => value / norm)
  const total = values.reduce((a, b) => a + b, 0)
  const ranked: ChordCandidateResponse[] = []
  for (let root = 0; root < 12; root++) {
    for (const quality of ['major', 'minor'] as const) {
      const sum = INTERVALS[quality].reduce((value, interval) => value + values[(root + interval) % 12], 0)
      ranked.push({
        label: NAMES[root] + '_' + quality, root: NAMES[root], quality,
        similarity: Math.min(1, sum / Math.sqrt(3)), chord_tone_ratio: Math.min(1, sum / total),
      })
    }
  }
  ranked.sort((a, b) => b.similarity - a.similarity)
  const best = ranked[0]
  const margin = Math.max(0, best.similarity - ranked[1].similarity)
  const confidence = Math.min(1, best.similarity * (0.75 + 0.25 * Math.min(1, margin / 0.10)))
  Object.assign(base, { candidates: ranked.slice(0, 3), confidence, similarity: best.similarity, margin, chord_tone_ratio: best.chord_tone_ratio })
  if (best.similarity < 0.65) return reject('low_similarity')
  if (best.chord_tone_ratio < 0.39) return reject('low_chord_tone_ratio')
  if (margin < 0.02) return reject('ambiguous')
  const root = NAMES.indexOf(best.root)
  // 三个组成音都要有能量支持，避免单音被模板强行识别为和弦。
  if (INTERVALS[best.quality].some(interval => values[(root + interval) % 12] < Math.max(...values) * 0.12)) {
    return reject('low_chord_tone_ratio')
  }
  if (confidence < 0.55) return reject('low_confidence')
  return { ...base, recognized: true, silence: false, label: best.label, root: best.root, quality: best.quality, rejection_reason: '' }
}

export class ChordStream {
  private readonly stream: WindowStream
  private history: (ChordAnalysisResponse | null)[] = []
  private rejected = 0
  readonly windowSize: number

  constructor(private readonly rate: number) {
    this.windowSize = chordWindowSize(rate)
    this.stream = new WindowStream(this.windowSize, 2048)
  }

  push(frame: Float32Array): ChordAnalysisResponse[] {
    return this.stream.push(frame, window => this.analyze(window))
  }

  private analyze(window: Float32Array): ChordAnalysisResponse {
    const started = performance.now()
    let energy = 0
    let sum = 0
    for (const sample of window) {
      if (!Number.isFinite(sample)) throw new Error('音频包含非有限数值')
      energy += sample * sample
      sum += sample
    }
    const mean = sum / window.length
    const centered = Float32Array.from(window, sample => sample - mean)
    const silence = energy / window.length < 1e-6
    const raw: ChordAnalysisResponse = silence ? {
      ...classifyChroma(Array<number>(12).fill(0)), recognized: false, silence: true,
      signal_state: 'silence', label: null, root: null, quality: null, rejection_reason: 'silence',
    } : classifyChroma(extractChroma(centered, this.rate))
    raw.analysis_window_size = this.windowSize
    raw.analysis_time_ms = performance.now() - started
    this.history.push(raw.recognized ? raw : null)
    if (this.history.length > 5) this.history.shift()
    if (!raw.recognized) {
      raw.clear_display = ++this.rejected >= 3
      if (raw.clear_display) this.history = []
      return raw
    }
    this.rejected = 0
    const counts = new Map<string, number>()
    for (const item of this.history) if (item?.recognized) counts.set(item.label, (counts.get(item.label) ?? 0) + 1)
    const votes = counts.get(raw.label) ?? 0
    const maximum = Math.max(...counts.values())
    raw.sample_count = votes
    raw.stability = Math.round(votes / this.history.length * Math.min(1, votes / 3) * 100) / 100
    raw.signal_state = votes >= 3 && votes >= maximum ? 'stable' : 'unstable'
    return raw
  }
}
