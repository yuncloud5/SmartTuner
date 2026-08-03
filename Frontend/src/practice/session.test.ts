import { describe, expect, it } from 'vitest'
import { getPracticePreset } from './presets'
import {
  applyPracticeRecognition,
  createPracticeSession,
  skipCurrentChord,
  tickPracticeSession,
} from './session'
import type { PracticeRecognitionEvent, PracticeSession } from './types'

const preset = getPracticePreset('four-chord-loop')!
const stable = (label: string): PracticeRecognitionEvent => ({
  recognized: true,
  signalState: 'stable',
  label,
})
const unstable: PracticeRecognitionEvent = {
  recognized: false,
  signalState: 'unstable',
  label: null,
}

function recognizing(atMs = 0): PracticeSession {
  return tickPracticeSession(createPracticeSession(preset, atMs), atMs + 3_000)
}

function completeCurrent(session: PracticeSession, startMs: number): PracticeSession {
  let next = applyPracticeRecognition(session, stable(session.attempts[session.currentTargetIndex].targetLabel), startMs)
  next = applyPracticeRecognition(next, stable(next.attempts[next.currentTargetIndex].targetLabel), startMs + 250)
  return applyPracticeRecognition(next, stable(next.attempts[next.currentTargetIndex].targetLabel), startMs + 500)
}

describe('practice session state machine', () => {
  it('moves from countdown to recognizing only after 3000 ms and starts its clock at that tick', () => {
    const created = createPracticeSession(preset, 100)
    expect(created.phase).toBe('countdown')
    expect(tickPracticeSession(created, 3_099).phase).toBe('countdown')

    const active = tickPracticeSession(created, 3_100)
    expect(active.phase).toBe('recognizing')
    expect(active.recognizingStartedAtMs).toBe(3_100)
    expect(active.attempts[0].startedAtMs).toBe(3_100)
  })

  it('returns a new state without mutating the input session', () => {
    const session = recognizing()
    const next = applyPracticeRecognition(session, stable('C_major'), 3_010)
    expect(next).not.toBe(session)
    expect(session.correctHitCount).toBe(0)
    expect(session.attempts[0].errorCount).toBe(0)
  })

  it('requires three continuous stable windows and 500 ms actual hold before success', () => {
    let session = recognizing()
    session = applyPracticeRecognition(session, stable('C_major'), 3_000)
    session = applyPracticeRecognition(session, stable('C_major'), 3_250)
    expect(session.phase).toBe('recognizing')
    expect(session.correctHitCount).toBe(2)

    session = applyPracticeRecognition(session, stable('C_major'), 3_499)
    expect(session.phase).toBe('recognizing')
    session = applyPracticeRecognition(session, stable('C_major'), 3_500)
    expect(session.phase).toBe('current_chord_completed')
    expect(session.attempts[0]).toMatchObject({ status: 'success', durationMs: 500 })
  })

  it('resets the correct sequence when a matching-window gap exceeds 1500 ms', () => {
    let session = recognizing()
    session = applyPracticeRecognition(session, stable('C_major'), 3_000)
    session = applyPracticeRecognition(session, stable('C_major'), 3_400)
    session = applyPracticeRecognition(session, stable('C_major'), 4_901)
    expect(session.correctHitCount).toBe(1)
    expect(session.phase).toBe('recognizing')

    session = applyPracticeRecognition(session, stable('C_major'), 5_151)
    session = applyPracticeRecognition(session, stable('C_major'), 5_401)
    expect(session.phase).toBe('current_chord_completed')
  })

  it('counts one error per continuous stable wrong-label segment and resets it on correct or unstable input', () => {
    let session = recognizing()
    session = applyPracticeRecognition(session, stable('G_major'), 3_010)
    session = applyPracticeRecognition(session, stable('G_major'), 3_020)
    session = applyPracticeRecognition(session, stable('A_minor'), 3_030)
    expect(session.attempts[0].errorCount).toBe(2)

    session = applyPracticeRecognition(session, stable('C_major'), 3_040)
    session = applyPracticeRecognition(session, stable('G_major'), 3_050)
    session = applyPracticeRecognition(session, unstable, 3_060)
    session = applyPracticeRecognition(session, stable('G_major'), 3_070)
    expect(session.attempts[0].errorCount).toBe(4)
  })

  it('times out a target at 15000 ms, skips explicitly, and preserves per-target durations', () => {
    let timeout = recognizing()
    timeout = tickPracticeSession(timeout, 18_000)
    expect(timeout.phase).toBe('current_chord_completed')
    expect(timeout.attempts[0]).toMatchObject({ status: 'timed_out', durationMs: 15_000 })

    let skipped = recognizing()
    skipped = skipCurrentChord(skipped, 4_234)
    expect(skipped.phase).toBe('current_chord_completed')
    expect(skipped.attempts[0]).toMatchObject({ status: 'skipped', durationMs: 1_234 })
  })

  it('gives timeout priority over skip at the exact target deadline', () => {
    const session = skipCurrentChord(recognizing(), 18_000)
    expect(session.phase).toBe('current_chord_completed')
    expect(session.attempts[0]).toMatchObject({
      status: 'timed_out',
      completedAtMs: 18_000,
      durationMs: 15_000,
    })
    expect(session.feedbackStartedAtMs).toBe(18_000)

    const late = skipCurrentChord(recognizing(), 20_000)
    expect(late.attempts[0]).toMatchObject({
      status: 'timed_out', completedAtMs: 18_000, durationMs: 15_000,
    })
    expect(late.feedbackStartedAtMs).toBe(18_000)
  })

  it('gives timeout priority over an otherwise successful recognition at the exact deadline', () => {
    let session = recognizing()
    session = applyPracticeRecognition(session, stable('C_major'), 17_500)
    session = applyPracticeRecognition(session, stable('C_major'), 17_750)
    session = applyPracticeRecognition(session, stable('C_major'), 18_000)

    expect(session.phase).toBe('current_chord_completed')
    expect(session.attempts[0]).toMatchObject({
      status: 'timed_out',
      completedAtMs: 18_000,
      durationMs: 15_000,
    })

    const late = applyPracticeRecognition(recognizing(), stable('C_major'), 20_000)
    expect(late.attempts[0]).toMatchObject({
      status: 'timed_out', completedAtMs: 18_000, durationMs: 15_000,
    })
    expect(late.feedbackStartedAtMs).toBe(18_000)
  })

  it('anchors late timeout catch-up to logical deadlines for attempts, feedback, next starts, and total time', () => {
    const beforeFinalFeedbackEnds = tickPracticeSession(recognizing(), 65_799)
    expect(beforeFinalFeedbackEnds.phase).toBe('current_chord_completed')
    expect(beforeFinalFeedbackEnds.attempts.map((attempt) => attempt.startedAtMs)).toEqual([
      3_000, 18_700, 34_400, 50_100,
    ])
    expect(beforeFinalFeedbackEnds.attempts.map((attempt) => attempt.completedAtMs)).toEqual([
      18_000, 33_700, 49_400, 65_100,
    ])
    expect(beforeFinalFeedbackEnds.attempts.map((attempt) => attempt.durationMs)).toEqual([
      15_000, 15_000, 15_000, 15_000,
    ])
    expect(beforeFinalFeedbackEnds.feedbackStartedAtMs).toBe(65_100)
    expect(beforeFinalFeedbackEnds.totalDurationMs).toBe(62_100)

    const completed = tickPracticeSession(beforeFinalFeedbackEnds, 70_000)
    expect(completed.phase).toBe('exercise_completed')
    expect(completed.totalDurationMs).toBe(62_100)
    expect(completed.lastUpdatedAtMs).toBe(70_000)
  })

  it('holds completion feedback for 700 ms, then moves through every target and ends after the final feedback', () => {
    let session = recognizing()
    session = completeCurrent(session, 3_000)
    expect(tickPracticeSession(session, 4_199).phase).toBe('current_chord_completed')
    session = tickPracticeSession(session, 4_200)
    expect(session).toMatchObject({ phase: 'recognizing', currentTargetIndex: 1 })

    for (let index = 1; index < preset.targets.length; index += 1) {
      session = completeCurrent(session, session.lastUpdatedAtMs)
      if (index < preset.targets.length - 1) {
        session = tickPracticeSession(session, session.lastUpdatedAtMs + 700)
      }
    }
    expect(session.phase).toBe('current_chord_completed')
    session = tickPracticeSession(session, session.lastUpdatedAtMs + 700)
    expect(session.phase).toBe('exercise_completed')
    expect(session.attempts.map((attempt) => attempt.durationMs)).toEqual([500, 500, 500, 500])
    // 4 x 500 ms target holds plus 3 x 700 ms inter-target feedback.
    expect(session.totalDurationMs).toBe(4_100)
  })

  it('rejects non-finite and backwards timestamps instead of producing negative durations', () => {
    const session = recognizing()
    expect(() => tickPracticeSession(session, Number.NaN)).toThrow(RangeError)
    expect(() => applyPracticeRecognition(session, stable('C_major'), 2_999)).toThrow(RangeError)
    expect(() => skipCurrentChord(session, Infinity)).toThrow(RangeError)
  })
})
