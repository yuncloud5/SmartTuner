import type {
  PracticePreset,
  PracticeRecognitionEvent,
  PracticeSession,
  PracticeTargetAttempt,
  PracticeTargetStatus,
} from './types'

const COUNTDOWN_MS = 3_000
const REQUIRED_STABLE_HITS = 3
const REQUIRED_HOLD_MS = 500
const MAX_MATCH_GAP_MS = 1_500
const TARGET_TIMEOUT_MS = 15_000
const FEEDBACK_MS = 700

function assertTime(nowMs: number, previousMs?: number): void {
  if (!Number.isFinite(nowMs) || (previousMs !== undefined && nowMs < previousMs)) {
    throw new RangeError('Practice time must be finite and monotonic')
  }
}

function snapshotPreset(preset: PracticePreset): PracticePreset {
  return Object.freeze({ ...preset, targets: Object.freeze([...preset.targets]) })
}

function makeAttempts(preset: PracticePreset): readonly PracticeTargetAttempt[] {
  return preset.targets.map((targetLabel, targetIndex) => ({
    targetIndex,
    targetLabel,
    status: 'pending',
    startedAtMs: null,
    completedAtMs: null,
    durationMs: null,
    errorCount: 0,
  }))
}

function replaceAttempt(
  attempts: readonly PracticeTargetAttempt[],
  index: number,
  patch: Partial<PracticeTargetAttempt>,
): readonly PracticeTargetAttempt[] {
  return attempts.map((attempt, attemptIndex) => (
    attemptIndex === index ? { ...attempt, ...patch } : attempt
  ))
}

function resetRecognitionTracking(): Pick<PracticeSession,
  'correctHitCount' | 'correctHoldStartedAtMs' | 'lastCorrectAtMs' | 'currentErrorLabel'> {
  return {
    correctHitCount: 0,
    correctHoldStartedAtMs: null,
    lastCorrectAtMs: null,
    currentErrorLabel: null,
  }
}

function withTime(session: PracticeSession, nowMs: number): PracticeSession {
  assertTime(nowMs, session.lastUpdatedAtMs)
  return { ...session, lastUpdatedAtMs: nowMs }
}

function currentAttempt(session: PracticeSession): PracticeTargetAttempt {
  const attempt = session.attempts[session.currentTargetIndex]
  if (!attempt) throw new Error('Practice session has no current target')
  return attempt
}

function finishCurrentAttempt(
  session: PracticeSession,
  status: Extract<PracticeTargetStatus, 'success' | 'timed_out' | 'skipped'>,
  nowMs: number,
): PracticeSession {
  const attempt = currentAttempt(session)
  if (attempt.startedAtMs === null) throw new Error('Cannot finish an unstarted practice target')
  const durationMs = status === 'timed_out'
    ? TARGET_TIMEOUT_MS
    : nowMs - attempt.startedAtMs
  const isLastTarget = session.currentTargetIndex === session.attempts.length - 1
  const totalDurationMs = isLastTarget && session.recognizingStartedAtMs !== null
    ? nowMs - session.recognizingStartedAtMs
    : session.totalDurationMs

  return {
    ...session,
    phase: 'current_chord_completed',
    lastUpdatedAtMs: nowMs,
    attempts: replaceAttempt(session.attempts, session.currentTargetIndex, {
      status,
      completedAtMs: nowMs,
      durationMs,
    }),
    feedbackStartedAtMs: nowMs,
    finishedAtMs: isLastTarget ? nowMs : null,
    totalDurationMs,
    ...resetRecognitionTracking(),
  }
}

function startTarget(session: PracticeSession, nowMs: number, targetIndex: number): PracticeSession {
  return {
    ...session,
    phase: 'recognizing',
    lastUpdatedAtMs: nowMs,
    currentTargetIndex: targetIndex,
    attempts: replaceAttempt(session.attempts, targetIndex, {
      status: 'active',
      startedAtMs: nowMs,
      completedAtMs: null,
      durationMs: null,
    }),
    feedbackStartedAtMs: null,
    finishedAtMs: null,
    ...resetRecognitionTracking(),
  }
}

export function createPracticeSession(preset: PracticePreset, nowMs: number): PracticeSession {
  assertTime(nowMs)
  if (preset.targets.length === 0) throw new RangeError('Practice preset must contain at least one target')
  const presetSnapshot = snapshotPreset(preset)
  return {
    preset: presetSnapshot,
    phase: 'countdown',
    createdAtMs: nowMs,
    lastUpdatedAtMs: nowMs,
    currentTargetIndex: 0,
    attempts: makeAttempts(presetSnapshot),
    currentRecognition: null,
    recognizingStartedAtMs: null,
    feedbackStartedAtMs: null,
    finishedAtMs: null,
    totalDurationMs: 0,
    ...resetRecognitionTracking(),
  }
}

export function tickPracticeSession(session: PracticeSession, nowMs: number): PracticeSession {
  let next = withTime(session, nowMs)
  if (next.phase === 'countdown' && nowMs - next.createdAtMs >= COUNTDOWN_MS) {
    next = startTarget({ ...next, recognizingStartedAtMs: nowMs }, nowMs, 0)
  } else if (next.phase === 'recognizing') {
    const attempt = currentAttempt(next)
    if (attempt.startedAtMs !== null && nowMs - attempt.startedAtMs >= TARGET_TIMEOUT_MS) {
      next = finishCurrentAttempt(next, 'timed_out', nowMs)
    }
  } else if (next.phase === 'current_chord_completed' && next.feedbackStartedAtMs !== null
      && nowMs - next.feedbackStartedAtMs >= FEEDBACK_MS) {
    if (next.currentTargetIndex === next.attempts.length - 1) {
      next = { ...next, phase: 'exercise_completed', lastUpdatedAtMs: nowMs }
    } else {
      next = startTarget(next, nowMs, next.currentTargetIndex + 1)
    }
  }
  return next
}

export function applyPracticeRecognition(
  session: PracticeSession,
  event: PracticeRecognitionEvent,
  nowMs: number,
): PracticeSession {
  let next = withTime(session, nowMs)
  next = { ...next, currentRecognition: { ...event } }
  if (next.phase !== 'recognizing') return next

  const attempt = currentAttempt(next)
  if (attempt.startedAtMs !== null && nowMs - attempt.startedAtMs >= TARGET_TIMEOUT_MS) {
    return finishCurrentAttempt(next, 'timed_out', nowMs)
  }
  const targetMatches = event.recognized && event.signalState === 'stable' && event.label === attempt.targetLabel
  if (targetMatches) {
    const canContinue = next.lastCorrectAtMs !== null
      && nowMs - next.lastCorrectAtMs <= MAX_MATCH_GAP_MS
    const correctHoldStartedAtMs = canContinue ? next.correctHoldStartedAtMs : nowMs
    const correctHitCount = canContinue ? next.correctHitCount + 1 : 1
    next = {
      ...next,
      correctHitCount,
      correctHoldStartedAtMs,
      lastCorrectAtMs: nowMs,
      currentErrorLabel: null,
    }
    if (correctHoldStartedAtMs !== null
      && correctHitCount >= REQUIRED_STABLE_HITS
      && nowMs - correctHoldStartedAtMs >= REQUIRED_HOLD_MS) {
      return finishCurrentAttempt(next, 'success', nowMs)
    }
    return next
  }

  const isStableWrongLabel = event.recognized && event.signalState === 'stable' && typeof event.label === 'string'
  if (!isStableWrongLabel) {
    return { ...next, ...resetRecognitionTracking() }
  }
  const isNewErrorSegment = next.currentErrorLabel !== event.label
  return {
    ...next,
    attempts: isNewErrorSegment
      ? replaceAttempt(next.attempts, next.currentTargetIndex, { errorCount: attempt.errorCount + 1 })
      : next.attempts,
    currentErrorLabel: event.label,
    correctHitCount: 0,
    correctHoldStartedAtMs: null,
    lastCorrectAtMs: null,
  }
}

export function skipCurrentChord(session: PracticeSession, nowMs: number): PracticeSession {
  const next = withTime(session, nowMs)
  return next.phase === 'recognizing' ? finishCurrentAttempt(next, 'skipped', nowMs) : next
}

export const PRACTICE_TIMING = Object.freeze({
  countdownMs: COUNTDOWN_MS,
  requiredStableHits: REQUIRED_STABLE_HITS,
  requiredHoldMs: REQUIRED_HOLD_MS,
  maxMatchGapMs: MAX_MATCH_GAP_MS,
  targetTimeoutMs: TARGET_TIMEOUT_MS,
  feedbackMs: FEEDBACK_MS,
})
