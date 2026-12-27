import { describe, expect, it } from 'vitest'
import { midiToFrequency, pianoWindowSize } from '@/audio/piano/pitchDetector'
import { GuitarTunerStream, noteToMidi } from './guitarTuner'
import { ChordStream, chordWindowSize, classifyChroma, extractChroma } from './chordAnalyzer'

function wave(midis: number[], rate: number, length: number, cents = 0): Float32Array {
  return Float32Array.from({ length }, (_, i) => midis.reduce((sum, midi) =>
    sum + 0.15 * Math.sin(2 * Math.PI * midiToFrequency(midi) * 2 ** (cents / 1200) * i / rate), 0))
}
function last<T>(items: T[]): T | undefined { return items[items.length - 1] }

describe('浏览器吉他调音', () => {
  it('先识别频率，再按自定义目标计算正负音分并稳定确认', () => {
    const rate = 48000
    for (const cents of [-20, 0, 20]) {
      const stream = new GuitarTunerStream(rate, ['D2', 'A2'])
      const results = stream.push(wave([38], rate, pianoWindowSize(rate) + 4096, cents))
      expect(last(results)).toMatchObject({
        signal_state: 'stable', target_note: 'D2', string_index: 1,
        status: cents < 0 ? 'flat' : cents > 0 ? 'sharp' : 'in_tune',
      })
      const result = last(results)
      expect(result && !result.silence ? result.cents_error : Infinity).toBeCloseTo(cents, 0)
    }
    expect(noteToMidi('E2')).toBe(40)
    expect(() => noteToMidi('H2')).toThrow()
  })

  it('持续静音清除稳定读数', () => {
    const rate = 16000
    const stream = new GuitarTunerStream(rate, ['E2'])
    stream.push(wave([40], rate, pianoWindowSize(rate) + 4096))
    expect(last(stream.push(new Float32Array(pianoWindowSize(rate) + 4096))))
      .toMatchObject({ silence: true, clear_display: true })
  })
})

describe('浏览器 STFT 和弦识别', () => {
  it('识别全部 24 种大小三和弦模板', () => {
    for (let root = 0; root < 12; root++) {
      for (const quality of ['major', 'minor'] as const) {
        const chroma = Array<number>(12).fill(0)
        for (const interval of [0, quality === 'major' ? 4 : 3, 7]) chroma[(root + interval) % 12] = 1
        expect(classifyChroma(chroma)).toMatchObject({ recognized: true, quality })
      }
    }
  })

  it('从多个采样率的合成波形识别和弦并跨窗确认', () => {
    for (const rate of [16000, 44100, 48000]) {
      const size = chordWindowSize(rate)
      for (const [notes, label] of [
        [[48, 52, 55], 'C_major'], [[45, 48, 52], 'A_minor'],
        [[43, 47, 50], 'G_major'], [[41, 45, 48], 'F_major'],
      ] as [number[], string][]) {
        const stream = new ChordStream(rate)
        const results = stream.push(wave(notes, rate, size + 4096))
        expect(last(results), rate + ' ' + label).toMatchObject({
          recognized: true, label, signal_state: 'stable', sample_count: 3,
        })
      }
    }
  })

  it('从合成波形覆盖十二个根音的大小三和弦', () => {
    const rate = 48000
    const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    for (let root = 48; root < 60; root++) {
      for (const third of [3, 4]) {
        const stream = new ChordStream(rate)
        const result = stream.push(wave([root, root + third, root + 7], rate, chordWindowSize(rate)))[0]
        expect(result, root + ' / ' + third).toMatchObject({
          recognized: true, label: names[root - 48] + '_' + (third === 4 ? 'major' : 'minor'),
        })
      }
    }
  })

  it('拒绝静音、单音及无效色度', () => {
    const rate = 48000
    const size = chordWindowSize(rate)
    const silence = new ChordStream(rate).push(new Float32Array(size))[0]
    expect(silence).toMatchObject({ recognized: false, silence: true })
    const chroma = extractChroma(wave([48], rate, size), rate)
    expect(classifyChroma(chroma).recognized).toBe(false)
    expect(classifyChroma(Array<number>(12).fill(1)).recognized).toBe(false)
    expect(classifyChroma([NaN]).recognized).toBe(false)
  })

  it('不将带有泛音的单弦信号识别为三和弦', () => {
    const rate = 48000
    const size = chordWindowSize(rate)
    const base = midiToFrequency(40)
    const frame = Float32Array.from({ length: size }, (_, i) =>
      [1, 0.5, 0.3, 0.2, 0.12].reduce((sum, amplitude, harmonic) =>
        sum + 0.15 * amplitude * Math.sin(2 * Math.PI * base * (harmonic + 1) * i / rate), 0))
    expect(new ChordStream(rate).push(frame)[0].recognized).toBe(false)
  })

  it('识别带泛音的常见开放和弦合成输入', () => {
    const rate = 48000
    for (const [notes, label] of [
      [[48, 52, 55, 60, 64], 'C_major'],
      [[43, 47, 50, 55, 59, 67], 'G_major'],
      [[45, 52, 57, 60, 64], 'A_minor'],
      [[41, 48, 53, 57, 60, 65], 'F_major'],
    ] as [number[], string][]) {
      const frame = Float32Array.from({ length: chordWindowSize(rate) }, (_, i) =>
        notes.reduce((sum, midi, voice) => {
          const phase = 2 * Math.PI * midiToFrequency(midi) * i / rate
          return sum + [1, 0.45, 0.25, 0.13, 0.08].reduce((partial, amplitude, harmonic) =>
            partial + amplitude * Math.sin(phase * (harmonic + 1) + voice * 0.3), 0) * 0.04
        }, 0))
      expect(new ChordStream(rate).push(frame)[0], label).toMatchObject({ recognized: true, label })
    }
  })
})
