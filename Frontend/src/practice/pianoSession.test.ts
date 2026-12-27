import { describe, expect, it } from 'vitest'
import type { PianoObservation } from '@/audio/piano/pianoStream'
import { frequencyToPianoNote } from '@/audio/piano/pitchDetector'
import {
  createPianoSession, observePianoSession, pianoNoteName, stopPianoSession,
} from './pianoSession'

function note(midi: number): PianoObservation {
  return {
    ...frequencyToPianoNote(440 * 2 ** ((midi - 69) / 12))!,
    signal_state: 'stable',
  }
}

describe('钢琴练习', () => {
  it('按目标推进并在最后一个音符完成', () => {
    let session = createPianoSession([60, 62], 100)
    session = observePianoSession(session, note(60), 200)
    expect(session.index).toBe(1)
    session = observePianoSession(session, note(62), 400)
    expect(session).toMatchObject({ index: 2, phase: 'complete', finishedAt: 400 })
    expect(pianoNoteName(60)).toBe('C4')
  })

  it('同一持续音不能完成两个目标，持续静音后允许重复', () => {
    let session = createPianoSession([60, 60], 0)
    session = observePianoSession(session, note(60), 100)
    expect(session.feedback).toBe('repeat')
    session = observePianoSession(session, note(60), 200)
    expect(session.index).toBe(1)
    session = observePianoSession(session, { silence: true, signal_state: 'silence', clear_display: true }, 300)
    session = observePianoSession(session, note(60), 400)
    expect(session.phase).toBe('complete')
  })

  it('错误只按新识别音计数，停止后不再推进', () => {
    let session = createPianoSession([60], 0)
    session = observePianoSession(session, note(62), 100)
    session = observePianoSession(session, note(62), 200)
    expect(session).toMatchObject({ index: 0, errors: 1, feedback: 'incorrect' })
    session = stopPianoSession(session, 300)
    expect(observePianoSession(session, note(60), 400)).toBe(session)
    expect(session).toMatchObject({ phase: 'stopped', finishedAt: 300 })
  })

  it('忽略不稳定结果并拒绝无效目标', () => {
    const session = createPianoSession([60], 0)
    expect(observePianoSession(session, { ...note(60), signal_state: 'unstable' } as PianoObservation, 100)).toBe(session)
    expect(() => createPianoSession([], 0)).toThrow()
    expect(() => createPianoSession([109], 0)).toThrow()
  })
})
