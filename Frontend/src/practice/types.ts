export type PracticePhase =
  | 'idle'
  | 'countdown'
  | 'recognizing'
  | 'current_chord_completed'
  | 'exercise_completed'

export interface PracticePreset {
  readonly id: string
  readonly name: string
  readonly difficulty: 'beginner' | 'advanced'
  readonly targets: readonly string[]
}

export interface PracticeRecognitionEvent {
  readonly recognized: boolean
  readonly signalState: 'stable' | 'unstable' | 'silence'
  readonly label: string | null
}

export type PracticeTargetStatus = 'pending' | 'active' | 'success' | 'timed_out' | 'skipped'

export interface PracticeTargetAttempt {
  readonly targetIndex: number
  readonly targetLabel: string
  readonly status: PracticeTargetStatus
  readonly startedAtMs: number | null
  readonly completedAtMs: number | null
  readonly durationMs: number | null
  readonly errorCount: number
}

export interface PracticeSession {
  readonly preset: PracticePreset
  readonly phase: PracticePhase
  readonly createdAtMs: number
  readonly lastUpdatedAtMs: number
  readonly currentTargetIndex: number
  readonly attempts: readonly PracticeTargetAttempt[]
  readonly currentRecognition: PracticeRecognitionEvent | null
  readonly recognizingStartedAtMs: number | null
  readonly feedbackStartedAtMs: number | null
  readonly finishedAtMs: number | null
  readonly totalDurationMs: number
  readonly correctHitCount: number
  readonly correctHoldStartedAtMs: number | null
  readonly lastCorrectAtMs: number | null
  readonly currentErrorLabel: string | null
}

export interface PracticeMetrics {
  readonly completionRate: number
  readonly accuracyRate: number
  readonly score: number
  readonly successfulTargets: number
  readonly timeoutOrSkippedTargets: number
  readonly totalErrors: number
  readonly totalDurationMs: number
}

export interface PracticeScorableAttempt {
  readonly status: PracticeTargetStatus
  readonly errorCount: number
}

export type PracticeSuggestionCode =
  | 'practice-missed-target'
  | 'practice-error-transition'
  | 'practice-reduce-switch-gap'
  | 'practice-increase-difficulty'

export interface PracticeSuggestion {
  readonly code: PracticeSuggestionCode
  readonly message: string
  readonly targetLabel: string | null
}

export interface PracticeHistoryAttempt {
  readonly targetIndex: number
  readonly targetLabel: string
  readonly status: Extract<PracticeTargetStatus, 'success' | 'timed_out' | 'skipped'>
  readonly startedAtOffsetMs: number
  readonly completedAtOffsetMs: number
  readonly durationMs: number
  readonly errorCount: number
}

export interface PracticeHistoryRecord {
  readonly id: string
  readonly preset: PracticePreset
  readonly startedAtEpochMs: number
  readonly completedAtEpochMs: number
  readonly metrics: PracticeMetrics
  readonly attempts: readonly PracticeHistoryAttempt[]
  readonly suggestions: readonly PracticeSuggestion[]
}
