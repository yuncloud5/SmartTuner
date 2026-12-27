import { detectPianoNote, frequencyToPianoNote, midiToFrequency, pianoWindowSize } from '@/audio/piano/pitchDetector'
import type { TuningResult, SilenceResponse } from '@/types/tuner'
import { WindowStream } from './windowStream'

const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

export function noteToMidi(note: string): number {
  const match = /^([A-G]#?)([0-8])$/.exec(note)
  const pitchClass = match ? NAMES.indexOf(match[1]) : -1
  if (!match || pitchClass < 0) throw new Error('无效的目标音符')
  return (Number(match[2]) + 1) * 12 + pitchClass
}

export type LocalTuningResult = TuningResult | SilenceResponse

export class GuitarTunerStream {
  private readonly stream: WindowStream
  private readonly targets: { note: string; midi: number; frequency: number }[]
  private history: TuningResult[] = []
  private silenceCount = 0
  private lastStable: TuningResult | null = null

  constructor(private readonly sampleRate: number, notes: readonly string[]) {
    if (!notes.length) throw new Error('缺少目标调弦音符')
    this.targets = notes.map(note => {
      const midi = noteToMidi(note)
      return { note, midi, frequency: midiToFrequency(midi) }
    })
    this.stream = new WindowStream(pianoWindowSize(sampleRate), 2048)
  }

  push(frame: Float32Array): LocalTuningResult[] {
    return this.stream.push(frame, window => this.analyze(window))
  }

  private analyze(window: Float32Array): LocalTuningResult {
    const pitch = detectPianoNote(window, this.sampleRate)
    if (!pitch) {
      const clear = ++this.silenceCount >= 3
      if (clear) {
        this.history = []
        this.lastStable = null
      }
      return { silence: true, signal_state: 'silence', clear_display: clear }
    }
    this.silenceCount = 0
    // 先检测基频，再按音分距离选择目标弦。
    const targetIndex = this.targets.reduce((best, target, index) =>
      Math.abs(Math.log2(pitch.frequency / target.frequency)) <
      Math.abs(Math.log2(pitch.frequency / this.targets[best].frequency)) ? index : best, 0)
    const target = this.targets[targetIndex]
    const cents = 1200 * Math.log2(pitch.frequency / target.frequency)
    const raw: TuningResult = {
      silence: false, signal_state: 'unstable', stability: 0, sample_count: 1,
      frequency: pitch.frequency, note: frequencyToPianoNote(pitch.frequency)!.note,
      midi_note: pitch.midi_note, target_note: target.note, target_frequency: target.frequency,
      cents_error: cents, string_index: targetIndex + 1,
      status: Math.abs(cents) <= 4 ? 'in_tune' : cents > 0 ? 'sharp' : 'flat',
    }
    this.history.push(raw)
    if (this.history.length > 5) this.history.shift()
    const counts = new Map<number, number>()
    for (const item of this.history) counts.set(item.string_index!, (counts.get(item.string_index!) ?? 0) + 1)
    const winner = [...this.history].reverse().reduce((best, item) =>
      counts.get(item.string_index!)! > counts.get(best.string_index!)! ? item : best)
    const candidates = this.history.filter(item => item.string_index === winner.string_index)
    const values = candidates.map(item => item.cents_error).sort((a, b) => a - b)
    const spread = values[values.length - 1] - values[0]
    const stability = Math.round(candidates.length / this.history.length * Math.max(0, 1 - spread / 8) * 100) / 100
    if (candidates.length < 3 || spread > 8 || raw.string_index !== winner.string_index) {
      return { ...raw, stability, sample_count: candidates.length }
    }
    const mid = Math.floor(values.length / 2)
    const median = values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2
    const wasInTune = this.lastStable !== null && this.lastStable.string_index === raw.string_index && this.lastStable.status === 'in_tune'
    const status = Math.abs(median) <= (wasInTune ? 7 : 4) ? 'in_tune' : median > 0 ? 'sharp' : 'flat'
    const frequency = target.frequency * 2 ** (median / 1200)
    const result: TuningResult = {
      ...raw, signal_state: 'stable', stability, sample_count: candidates.length,
      cents_error: median, frequency, status,
      ...pitchFields(frequency),
    }
    this.lastStable = result
    return result
  }
}

function pitchFields(frequency: number): { note: string; midi_note: number } {
  const pitch = frequencyToPianoNote(frequency)!
  return { note: pitch.note, midi_note: pitch.midi_note }
}
