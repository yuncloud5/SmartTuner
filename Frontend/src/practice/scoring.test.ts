import { describe, expect, it } from 'vitest'
import { getPracticePreset } from './presets'
import { calculatePracticeMetrics, calculatePracticeMetricsFromAttempts, buildPracticeSuggestions } from './scoring'
import { createPracticeSession, skipCurrentChord, tickPracticeSession } from './session'
import type { PracticeMetrics, PracticeSession } from './types'

const preset = getPracticePreset('four-chord-loop')!

function completedBySkipping(selectedPreset = preset): PracticeSession {
  let session = tickPracticeSession(createPracticeSession(selectedPreset, 0), 3_000)
  for (let index = 0; index < selectedPreset.targets.length; index += 1) {
    session = skipCurrentChord(session, session.lastUpdatedAtMs + 1_000)
    session = tickPracticeSession(session, session.lastUpdatedAtMs + 700)
  }
  return session
}

describe('practice scoring and suggestions', () => {
  it('derives the same persisted metrics from completed attempts and a fractional duration', () => {
    const session = completedBySkipping()
    expect(calculatePracticeMetricsFromAttempts(session.attempts, 1_000.5)).toMatchObject({
      completionRate: 0, accuracyRate: 0, score: 0, timeoutOrSkippedTargets: 4, totalDurationMs: 1_000.5,
    })
  })
  it('calculates percentage metrics and rounded weighted score', () => {
    const session = completedBySkipping()
    const metrics = calculatePracticeMetrics(session)
    expect(metrics).toMatchObject({
      completionRate: 0,
      accuracyRate: 0,
      score: 0,
      successfulTargets: 0,
      timeoutOrSkippedTargets: 4,
      totalErrors: 0,
    })
  })

  it('uses zero rather than NaN for a defensive zero denominator', () => {
    const session = completedBySkipping()
    const noOutcomes = {
      ...session,
      attempts: session.attempts.map((attempt) => ({ ...attempt, status: 'pending' as const })),
    }
    expect(calculatePracticeMetrics(noOutcomes)).toMatchObject({ completionRate: 0, accuracyRate: 0, score: 0 })
  })

  it('rejects metrics calculation before exercise completion', () => {
    const active = tickPracticeSession(createPracticeSession(preset, 0), 3_000)
    expect(() => calculatePracticeMetrics(active)).toThrow('exercise_completed')
  })

  it('prioritizes the most frequently skipped or timed-out target in preset order', () => {
    const session = completedBySkipping()
    const metrics = calculatePracticeMetrics(session)
    expect(buildPracticeSuggestions(session, metrics)[0]).toMatchObject({
      code: 'practice-missed-target',
      targetLabel: 'C_major',
    })
  })

  it('aggregates repeated target labels before applying the deterministic preset-order tie-break', () => {
    const session = completedBySkipping(getPracticePreset('g-major-cadence')!)
    const successfulWithErrors = {
      ...session,
      attempts: session.attempts.map((attempt, index) => ({
        ...attempt,
        status: 'success' as const,
        errorCount: index === 0 || index === 1 || index === 3 ? 1 : 0,
      })),
    }
    const metrics: PracticeMetrics = {
      completionRate: 100,
      accuracyRate: 80,
      score: 92,
      successfulTargets: 4,
      timeoutOrSkippedTargets: 0,
      totalErrors: 3,
      totalDurationMs: 1_000,
    }
    expect(buildPracticeSuggestions(successfulWithErrors, metrics)[0]).toMatchObject({
      code: 'practice-error-transition', targetLabel: 'G_major',
    })
  })

  it('uses errors before slow timing, then treats exactly 8000 ms average as ready for harder practice', () => {
    const session = completedBySkipping()
    const errorMetrics: PracticeMetrics = {
      completionRate: 100,
      accuracyRate: 80,
      score: 92,
      successfulTargets: 4,
      timeoutOrSkippedTargets: 0,
      totalErrors: 1,
      totalDurationMs: 32_000,
    }
    const withError = {
      ...session,
      attempts: session.attempts.map((attempt, index) => ({
        ...attempt,
        status: 'success' as const,
        errorCount: index === 2 ? 1 : 0,
        durationMs: 8_000,
      })),
    }
    expect(buildPracticeSuggestions(withError, errorMetrics)[0]).toMatchObject({
      code: 'practice-error-transition', targetLabel: 'A_minor',
    })

    const perfectMetrics = { ...errorMetrics, accuracyRate: 100, score: 100, totalErrors: 0 }
    const perfectSession = {
      ...withError,
      attempts: withError.attempts.map((attempt) => ({ ...attempt, errorCount: 0 })),
    }
    expect(buildPracticeSuggestions(perfectSession, perfectMetrics)[0].code).toBe('practice-increase-difficulty')
    const slowPerfectSession = {
      ...perfectSession,
      attempts: perfectSession.attempts.map((attempt) => ({ ...attempt, durationMs: 8_001 })),
    }
    expect(buildPracticeSuggestions(slowPerfectSession, { ...perfectMetrics, totalDurationMs: 32_004 })[0].code)
      .toBe('practice-reduce-switch-gap')
  })
})
