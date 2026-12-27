import { describe, expect, it } from 'vitest'
import { fft } from './fft'
import { detectPianoNote, frequencyToPianoNote, midiToFrequency, pianoWindowSize } from './pitchDetector'
import { PianoNoteStabilizer, PianoStreamAnalyzer } from './pianoStream'
import reference from './pythonReference.json'

function tone(midi: number, rate: number, length = pianoWindowSize(rate)): Float32Array {
  const frequency = midiToFrequency(midi)
  return Float32Array.from({ length }, (_, i) => 0.2 * Math.sin(2 * Math.PI * frequency * i / rate))
}

describe('本地钢琴音高识别', () => {
  it.each(reference)('与 Python 合成对照一致：$sampleRate Hz、MIDI $midi', row => {
    const frequency = midiToFrequency(row.midi) * 2 ** (row.cents / 1200)
    const frame = Float32Array.from({ length: row.length }, (_, i) =>
      0.2 * row.harmonics.reduce((sum, amplitude, index) =>
        sum + amplitude * Math.sin(2 * Math.PI * frequency * (index + 1) * i / row.sampleRate), 0),
    )
    const result = detectPianoNote(frame, row.sampleRate)
    expect(row.python?.midi).toBe(row.midi)
    expect(result?.midi_note).toBe(row.python?.midi)
    const difference = 1200 * Math.log2((result?.frequency ?? 0) / (row.python?.frequency ?? 1))
    expect(Math.abs(difference)).toBeLessThan(10)
  })
  it('FFT 正逆变换可以还原输入', () => {
    const real = Float64Array.from([1, 2, 3, 4, 0, 0, 0, 0])
    const original = real.slice()
    const imaginary = new Float64Array(real.length)
    fft(real, imaginary)
    fft(real, imaginary, true)
    real.forEach((value, i) => expect(value).toBeCloseTo(original[i], 10))
  })

  it.each([
    [16000, 21], [44100, 60], [48000, 69], [48000, 96], [96000, 108],
  ])('在 %i Hz 采样率识别 MIDI %i', (rate, midi) => {
    const result = detectPianoNote(tone(midi, rate), rate)
    expect(result?.midi_note).toBe(midi)
    expect(Math.abs(result?.cents_error ?? Infinity)).toBeLessThan(10)
  })

  it('覆盖 88 个琴键的合成正弦单音', () => {
    const failures: number[] = []
    for (let midi = 21; midi <= 108; midi++) {
      const result = detectPianoNote(tone(midi, 48000), 48000)
      if (result?.midi_note !== midi) failures.push(midi)
    }
    expect(failures).toEqual([])
  }, 60_000)

  it('拒绝静音、非有限值及不足窗口的数据', () => {
    const frame = new Float32Array(pianoWindowSize(48000))
    expect(detectPianoNote(frame, 48000)).toBeNull()
    frame[5] = NaN
    expect(detectPianoNote(frame, 48000)).toBeNull()
    expect(detectPianoNote(tone(69, 48000, 512), 48000)).toBeNull()
    expect(() => pianoWindowSize(8000)).toThrow()
  })

  // 标准频率：440 Hz 对应 A4，音分偏差为 0。
  it('标准频率对应 A4，音分为零', () => {
    expect(frequencyToPianoNote(440)).toMatchObject({
      note: 'A4',
      midi_note: 69,
      cents_error: 0,
    })
  })

  // 正音分：实际频率高于标准频率时偏高。
  it('高于标准频率时音分为正数', () => {
    expect(frequencyToPianoNote(442)?.cents_error).toBeGreaterThan(0)
  })

  // 负音分：低于标准频率时偏低，-10 cents 表示比 A4 低 10 音分。
  it('低于标准频率时音分为负数', () => {
    const flatFrequency = 440 * 2 ** (-10 / 1200)
    const flatResult = frequencyToPianoNote(flatFrequency)!

    expect(flatResult).toMatchObject({
      note: 'A4',
      midi_note: 69,
    })
    expect(flatResult.cents_error).toBeCloseTo(-10, 6)

    console.log({
      frequency: flatFrequency,
      midi: flatResult.midi_note,
      note: flatResult.note,
      cents: flatResult.cents_error,
    })
  })

  // 异常输入：范围外、非数值和零频率都应被拒绝。
  it('拒绝范围外和非法频率', () => {
    expect(frequencyToPianoNote(10)).toBeNull()
    expect(frequencyToPianoNote(NaN)).toBeNull()
    expect(frequencyToPianoNote(0)).toBeNull()
  })

  it('跨帧确认并在持续静音后清屏', () => {
    const stabilizer = new PianoNoteStabilizer()
    const note = frequencyToPianoNote(440)!
    expect(stabilizer.push(note).signal_state).toBe('unstable')
    stabilizer.push(note)
    expect(stabilizer.push(note).signal_state).toBe('stable')
    expect(stabilizer.push(null)).toMatchObject({ clear_display: false })
    stabilizer.push(null)
    expect(stabilizer.push(null)).toMatchObject({ clear_display: true })
    expect(stabilizer.push(note).signal_state).toBe('unstable')
  })

  it('先填满窗口，再按采样步长输出', () => {
    const rate = 16000
    const stream = new PianoStreamAnalyzer(rate)
    const frame = tone(60, rate, pianoWindowSize(rate) + 4096)
    expect(stream.push(frame.subarray(0, 1000))).toHaveLength(0)
    const results = stream.push(frame.subarray(1000))
    expect(results).toHaveLength(3)
    expect(results[2]).toMatchObject({ signal_state: 'stable', midi_note: 60 })
  })


})
