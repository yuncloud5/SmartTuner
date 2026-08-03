import type {
  PracticeMetrics,
  PracticeScorableAttempt,
  PracticeSession,
  PracticeSuggestion,
} from './types'

function clampPercentage(value: number): number {
  return Math.min(100, Math.max(0, value))
}

function percentage(numerator: number, denominator: number): number {
  return denominator === 0 ? 0 : clampPercentage((numerator / denominator) * 100)
}

export function calculatePracticeMetricsFromAttempts(
  attempts: readonly PracticeScorableAttempt[],
  totalDurationMs: number,
): PracticeMetrics {
  const successfulTargets = attempts.filter((attempt) => attempt.status === 'success').length
  const timeoutOrSkippedTargets = attempts.filter((attempt) => (
    attempt.status === 'timed_out' || attempt.status === 'skipped'
  )).length
  const totalErrors = attempts.reduce((total, attempt) => total + attempt.errorCount, 0)
  const completionRate = percentage(successfulTargets, attempts.length)
  const accuracyRate = percentage(successfulTargets, successfulTargets + totalErrors + timeoutOrSkippedTargets)
  const score = Math.round(clampPercentage((completionRate * 0.6) + (accuracyRate * 0.4)))
  return {
    completionRate,
    accuracyRate,
    score,
    successfulTargets,
    timeoutOrSkippedTargets,
    totalErrors,
    totalDurationMs,
  }
}

export function calculatePracticeMetrics(session: PracticeSession): PracticeMetrics {
  if (session.phase !== 'exercise_completed') {
    throw new Error('Practice metrics are only available after exercise_completed')
  }
  return calculatePracticeMetricsFromAttempts(session.attempts, session.totalDurationMs)
}

function highestCountTarget(
  session: PracticeSession,
  countForAttempt: (attempt: PracticeSession['attempts'][number]) => number,
): string | null {
  let highestCount = 0
  let targetLabel: string | null = null
  const labelsInPresetOrder = [...new Set(session.attempts.map((attempt) => attempt.targetLabel))]
  for (const label of labelsInPresetOrder) {
    const count = session.attempts
      .filter((attempt) => attempt.targetLabel === label)
      .reduce((total, attempt) => total + countForAttempt(attempt), 0)
    if (count > highestCount) {
      highestCount = count
      targetLabel = label
    }
  }
  return targetLabel
}

export function buildPracticeSuggestions(
  session: PracticeSession,
  metrics: PracticeMetrics,
): readonly PracticeSuggestion[] {
  const missedTarget = highestCountTarget(session, (attempt) => (
    attempt.status === 'timed_out' || attempt.status === 'skipped' ? 1 : 0
  ))
  if (missedTarget !== null) {
    return [{
      code: 'practice-missed-target',
      targetLabel: missedTarget,
      message: `建议单独练习 ${missedTarget}，它是本次遗漏或超时最多的目标。`,
    }]
  }

  if (metrics.totalErrors > 0) {
    const errorTarget = highestCountTarget(session, (attempt) => attempt.errorCount)
    return [{
      code: 'practice-error-transition',
      targetLabel: errorTarget,
      message: `建议重点练习切换到 ${errorTarget ?? '当前目标'} 的转换。`,
    }]
  }

  const completedAttempts = session.attempts.filter((attempt) => attempt.status === 'success')
  const averageDurationMs = completedAttempts.length === 0
    ? 0
    : completedAttempts.reduce((total, attempt) => total + (attempt.durationMs ?? 0), 0) / completedAttempts.length
  if (metrics.completionRate === 100 && averageDurationMs > 8_000) {
    return [{
      code: 'practice-reduce-switch-gap',
      targetLabel: null,
      message: '建议逐步缩短和弦之间的切换时间。',
    }]
  }

  return [{
    code: 'practice-increase-difficulty',
    targetLabel: null,
    message: '表现稳定，建议提高难度或选择进阶预设。',
  }]
}
