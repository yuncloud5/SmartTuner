import type { PianoNoteResponse, PianoSilenceResponse } from '@/types/piano'
import { detectPianoNote, pianoWindowSize } from './pitchDetector'

export type PianoObservation = PianoNoteResponse | PianoSilenceResponse

/** 按 MIDI 音符和音分跨度投票。稳定仅表示时间一致，不能保证音名正确。 */
export class PianoNoteStabilizer {
  private history: PianoNoteResponse[] = []
  private silenceCount = 0

  push(note: PianoNoteResponse | null): PianoObservation {
    if (!note) {
      this.silenceCount++
      const clear = this.silenceCount >= 3
      if (clear) {
        this.history = []
        this.silenceCount = 0
      }
      return { silence: true, signal_state: 'silence', clear_display: clear }
    }
    this.silenceCount = 0
    this.history.push(note)
    if (this.history.length > 5) this.history.shift()

    // 票数相同时选择最近出现的音符，避免固定偏向较低音。
    let candidates: PianoNoteResponse[] = []
    for (let i = this.history.length - 1; i >= 0; i--) {
      const matching = this.history.filter(item => item.midi_note === this.history[i].midi_note)
      if (matching.length > candidates.length) candidates = matching
    }
    const cents = candidates.map(item => item.cents_error).sort((a, b) => a - b)
    const spread = cents[cents.length - 1] - cents[0]
    const stability = Math.round(candidates.length / this.history.length * Math.max(0, 1 - spread / 12) * 100) / 100
    if (candidates.length < 3 || spread > 12) {
      return { ...note, signal_state: 'unstable', stability, sample_count: candidates.length }
    }
    const middle = Math.floor(cents.length / 2)
    const median = cents.length % 2 ? cents[middle] : (cents[middle - 1] + cents[middle]) / 2
    const reference = candidates[candidates.length - 1]
    return {
      ...reference,
      signal_state: 'stable',
      stability,
      sample_count: candidates.length,
      frequency: reference.target_frequency * 2 ** (median / 1200),
      cents_error: median,
    }
  }
}

/** 把不定长采集帧拼成完整滑动窗口，每 2048 个采样点分析一次。 */
export class PianoStreamAnalyzer {
  private readonly window: Float32Array
  private readonly stabilizer = new PianoNoteStabilizer()
  private writeIndex = 0
  private filled = 0
  private sinceAnalysis = 0

  constructor(private readonly sampleRate: number) {
    this.window = new Float32Array(pianoWindowSize(sampleRate))
  }

  push(frame: Float32Array): PianoObservation[] {
    const results: PianoObservation[] = []
    for (const sample of frame) {
      this.window[this.writeIndex] = sample
      this.writeIndex = (this.writeIndex + 1) % this.window.length
      this.filled = Math.min(this.filled + 1, this.window.length)
      this.sinceAnalysis++
      if (this.filled < this.window.length || this.sinceAnalysis < 2048) continue
      this.sinceAnalysis = 0
      // 写指针指向最旧样本，按时间顺序还原窗口。
      const ordered = new Float32Array(this.window.length)
      const tail = this.window.subarray(this.writeIndex)
      ordered.set(tail)
      ordered.set(this.window.subarray(0, this.writeIndex), tail.length)
      results.push(this.stabilizer.push(detectPianoNote(ordered, this.sampleRate)))
    }
    return results
  }
}
