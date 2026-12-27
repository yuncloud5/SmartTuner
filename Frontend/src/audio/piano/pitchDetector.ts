import type { PianoNoteResponse } from '@/types/piano'
import { fft, nextPowerOfTwo } from './fft'

const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
export const PIANO_MIN_MIDI = 21
export const PIANO_MAX_MIDI = 108
const SILENCE_RMS = 5e-4
const YIN_THRESHOLD = 0.1

export function midiToFrequency(midi: number): number {
  return 440 * 2 ** ((midi - 69) / 12)
}

/** 按实际采样率收集足够的 A0 周期，避免低音窗口过短。 */
export function pianoWindowSize(sampleRate: number): number {
  if (!Number.isFinite(sampleRate) || sampleRate < 9_000 || sampleRate > 192_000) {
    throw new Error('钢琴识别需要 9–192 kHz 的有效采样率')
  }
  return Math.max(4096, Math.ceil(7 * sampleRate / midiToFrequency(PIANO_MIN_MIDI) / 1024) * 1024)
}

/** 将频率换算成最近的琴键及相对该琴键的音分偏差。 */
export function frequencyToPianoNote(frequency: number): PianoNoteResponse | null {
  if (!Number.isFinite(frequency) || frequency <= 0) return null
  const midi = Math.round(69 + 12 * Math.log2(frequency / 440))
  if (midi < PIANO_MIN_MIDI || midi > PIANO_MAX_MIDI) return null
  const target = midiToFrequency(midi)
  return {
    silence: false,
    signal_state: 'unstable',
    stability: 0,
    sample_count: 1,
    frequency,
    note: `${NOTE_NAMES[midi % 12]}${Math.floor(midi / 12) - 1}`,
    midi_note: midi,
    target_frequency: target,
    cents_error: 1200 * Math.log2(frequency / target),
  }
}

/** 用 FFT 自相关计算 YIN 差分，避免逐个延迟遍历整段音频。 */
function yinFrequency(audio: Float64Array, sampleRate: number): number | null {
  const maxLag = Math.min(Math.ceil(sampleRate / midiToFrequency(PIANO_MIN_MIDI - 1)), Math.floor(audio.length / 2))
  const minLag = Math.max(2, Math.floor(sampleRate / 4400))
  if (minLag >= maxLag) return null
  const size = nextPowerOfTwo(audio.length * 2)
  const real = new Float64Array(size)
  const imaginary = new Float64Array(size)
  real.set(audio)
  const energy = new Float64Array(audio.length + 1)
  for (let i = 0; i < audio.length; i++) energy[i + 1] = energy[i] + audio[i] ** 2
  fft(real, imaginary)
  // 功率谱的逆变换得到自相关；补零避免首尾循环相连。
  for (let i = 0; i < size; i++) {
    real[i] = real[i] ** 2 + imaginary[i] ** 2
    imaginary[i] = 0
  }
  fft(real, imaginary, true)
  const normalized = new Float64Array(maxLag + 1)
  normalized[0] = 1
  let cumulative = 0
  for (let lag = 1; lag <= maxLag; lag++) {
    const difference = Math.max(0, energy[audio.length - lag] + energy[audio.length] - energy[lag] - 2 * real[lag])
    cumulative += difference
    normalized[lag] = cumulative > 0 ? difference * lag / cumulative : 1
  }
  let best = minLag
  let foundTrough = false
  for (let lag = minLag; lag < maxLag; lag++) {
    if (normalized[lag] < normalized[best]) best = lag
    // 优先选择第一个低于阈值的谷底，减少选择倍周期的机会。
    if (normalized[lag] < YIN_THRESHOLD && normalized[lag + 1] >= normalized[lag]) {
      best = lag
      foundTrough = true
      break
    }
  }
  if (!foundTrough && normalized[maxLag] < normalized[best]) best = maxLag
  if (normalized[best] > 0.3) return null
  let refined = best
  if (best > 1 && best < maxLag) {
    const left = normalized[best - 1]
    const center = normalized[best]
    const right = normalized[best + 1]
    const denominator = left - 2 * center + right
    if (denominator !== 0) refined += 0.5 * (left - right) / denominator
  }
  return refined > 0 ? sampleRate / refined : null
}

/** 高音区频谱辅助只修正已有 YIN 候选，检测到较强次谐波时放弃修正。 */
function highRegisterFrequency(audio: Float64Array, sampleRate: number): number | null {
  const size = nextPowerOfTwo(audio.length)
  const real = new Float64Array(size)
  const imaginary = new Float64Array(size)
  for (let i = 0; i < audio.length; i++) {
    real[i] = audio[i] * (0.5 - 0.5 * Math.cos(2 * Math.PI * i / (audio.length - 1)))
  }
  fft(real, imaginary)
  const magnitudes = new Float64Array(size / 2 + 1)
  let peak = 0
  for (let i = 0; i < magnitudes.length; i++) {
    magnitudes[i] = Math.hypot(real[i], imaginary[i])
    if (magnitudes[i] > magnitudes[peak]) peak = i
  }
  const binHz = sampleRate / size
  const peakHz = peak * binHz
  if (peakHz < 1500 || peakHz > 4400 || peak === 0 || peak >= magnitudes.length - 1) return null
  const width = Math.max(8, peakHz * 0.02)
  for (const divisor of [2, 3]) {
    for (let i = Math.max(0, Math.ceil((peakHz / divisor - width) / binHz)); i <= Math.floor((peakHz / divisor + width) / binHz); i++) {
      if (magnitudes[i] >= 0.3 * magnitudes[peak]) return null
    }
  }
  const left = Math.log(magnitudes[peak - 1] + 1e-12)
  const center = Math.log(magnitudes[peak] + 1e-12)
  const right = Math.log(magnitudes[peak + 1] + 1e-12)
  const denominator = left - 2 * center + right
  const delta = denominator === 0 ? 0 : 0.5 * (left - right) / denominator
  return (peak + delta) * binHz
}

/** 单个完整窗口的识别入口。先判断原始 RMS，再去直流，避免放大静音噪声。 */
export function detectPianoNote(frame: Float32Array, sampleRate: number): PianoNoteResponse | null {
  const windowSize = pianoWindowSize(sampleRate)
  if (frame.length < windowSize) return null
  const source = frame.subarray(frame.length - windowSize)
  let sum = 0
  let energy = 0
  for (const sample of source) {
    if (!Number.isFinite(sample)) return null
    sum += sample
    energy += sample * sample
  }
  if (Math.sqrt(energy / source.length) < SILENCE_RMS) return null
  const mean = sum / source.length
  const centered = Float64Array.from(source, sample => sample - mean)
  const yin = yinFrequency(centered, sampleRate)
  if (yin === null) return null
  const frequency = highRegisterFrequency(centered, sampleRate) ?? yin
  return frequencyToPianoNote(frequency)
}
