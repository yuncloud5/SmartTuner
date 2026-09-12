import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  createPracticeHistoryRepository,
  type PracticeHistoryQuery,
  type PracticeHistoryRepository,
  type StorageLike,
} from '@/practice/history'
import { getPracticePreset } from '@/practice/presets'
import {
  buildPracticeSuggestions,
  calculatePracticeMetrics,
  calculatePracticeMetricsFromAttempts,
} from '@/practice/scoring'
import {
  applyPracticeRecognition,
  createPracticeSession,
  skipCurrentChord,
  tickPracticeSession,
} from '@/practice/session'
import type {
  PracticeHistoryRecord,
  PracticeMetrics,
  PracticeRecognitionEvent,
  PracticeSession,
  PracticeSuggestion,
} from '@/practice/types'

export interface PracticeStoreDependencies {
  readonly repository: PracticeHistoryRepository
  readonly monotonicNow: () => number
  readonly wallClockNow: () => number
  readonly createId: () => string
}

interface ActiveRun {
  readonly id: string
  readonly startedAtEpochMs: number
}

function unavailableStorage(): StorageLike {
  return {
    getItem: () => { throw new Error('localStorage unavailable') },
    setItem: () => { throw new Error('localStorage unavailable') },
    removeItem: () => { throw new Error('localStorage unavailable') },
  }
}

function defaultDependencies(): PracticeStoreDependencies {
  let storage: StorageLike = unavailableStorage()
  try {
    if (typeof globalThis.localStorage !== 'undefined') storage = globalThis.localStorage
  } catch {
    // Access itself can throw under browser privacy/security policies.
  }
  return {
    repository: createPracticeHistoryRepository(storage),
    monotonicNow: () => performance.now(),
    wallClockNow: () => Date.now(),
    createId: () => globalThis.crypto?.randomUUID?.() ?? `practice-${Date.now()}-${Math.random()}`,
  }
}

function completedRecord(session: PracticeSession, run: ActiveRun, completedAtEpochMs: number): PracticeHistoryRecord {
  const metrics = calculatePracticeMetricsFromAttempts(session.attempts, session.totalDurationMs)
  const suggestions = buildPracticeSuggestions(session, metrics)
  const recognizingStartedAtMs = session.recognizingStartedAtMs ?? 0
  return {
    id: run.id,
    preset: { ...session.preset, targets: [...session.preset.targets] },
    startedAtEpochMs: run.startedAtEpochMs,
    completedAtEpochMs,
    metrics,
    attempts: session.attempts.map((attempt) => ({
      targetIndex: attempt.targetIndex,
      targetLabel: attempt.targetLabel,
      status: attempt.status as 'success' | 'timed_out' | 'skipped',
      // Store only offsets from recognizing start: performance.now() is not a wall-clock identity.
      startedAtOffsetMs: (attempt.startedAtMs ?? recognizingStartedAtMs) - recognizingStartedAtMs,
      completedAtOffsetMs: (attempt.completedAtMs ?? recognizingStartedAtMs) - recognizingStartedAtMs,
      durationMs: attempt.durationMs ?? 0,
      errorCount: attempt.errorCount,
    })),
    suggestions: suggestions.map((suggestion) => ({ ...suggestion })),
  }
}

export function createPracticeStore(deps: PracticeStoreDependencies, storeId = 'practice') {
  return defineStore(storeId, () => {
    const selectedPresetId = ref('four-chord-loop')
    const session = ref<PracticeSession | null>(null)
    const historyRecords = ref<readonly PracticeHistoryRecord[]>([])
    const hasStoredValue = ref(false)
    const storageWarning = ref<string | null>(null)
    let activeRun: ActiveRun | null = null
    let persistAttemptedRunId: string | null = null

    const selectedPreset = computed(() => getPracticePreset(selectedPresetId.value) ?? null)
    const phase = computed(() => session.value?.phase ?? 'idle')
    const currentTarget = computed(() => session.value === null
      ? null
      : session.value.attempts[session.value.currentTargetIndex]?.targetLabel ?? null)
    const progress = computed(() => {
      const current = session.value
      if (current === null) return { current: 0, total: 0, completed: 0 }
      return {
        current: Math.min(current.currentTargetIndex + 1, current.attempts.length),
        total: current.attempts.length,
        completed: current.attempts.filter((attempt) => attempt.status !== 'pending' && attempt.status !== 'active').length,
      }
    })
    const metrics = computed<PracticeMetrics | null>(() => (
      session.value?.phase === 'exercise_completed' ? calculatePracticeMetrics(session.value) : null
    ))
    const suggestions = computed<readonly PracticeSuggestion[]>(() => (
      session.value?.phase === 'exercise_completed' && metrics.value !== null
        ? buildPracticeSuggestions(session.value, metrics.value)
        : []
    ))

    function updateStoredValue(hasValue: boolean, warning?: string): void {
      // A warning with false only means getItem failed; retain previously known reset availability.
      if (hasValue || warning === undefined) hasStoredValue.value = hasValue
    }

    function persistIfSettled(): void {
      const current = session.value
      if (current === null || current.finishedAtMs === null
        || activeRun === null
        || persistAttemptedRunId === activeRun.id) return
      // Domain time is monotonic; epoch time is only for display/history and may move backward.
      const completedAtEpochMs = Math.max(activeRun.startedAtEpochMs, deps.wallClockNow())
      // Completion callbacks may be repeated by a timer or late recognition event: append once per run.
      persistAttemptedRunId = activeRun.id
      const result = deps.repository.append(completedRecord(current, activeRun, completedAtEpochMs))
      updateStoredValue(result.hasStoredValue, result.warning)
      if (result.persisted) {
        historyRecords.value = result.records
        storageWarning.value = result.warning ?? null
      } else {
        storageWarning.value = result.warning ?? '练习历史未保存。'
      }
    }

    function selectPreset(id: string): boolean {
      if (session.value !== null && session.value.phase !== 'exercise_completed') return false
      if (getPracticePreset(id) === undefined) return false
      selectedPresetId.value = id
      return true
    }

    function start(): void {
      if (session.value !== null && session.value.phase !== 'exercise_completed') return
      const preset = selectedPreset.value
      if (preset === null) return
      const monotonicStartedAtMs = deps.monotonicNow()
      session.value = createPracticeSession(preset, monotonicStartedAtMs)
      activeRun = { id: deps.createId(), startedAtEpochMs: deps.wallClockNow() }
      persistAttemptedRunId = null
      storageWarning.value = null
    }

    function tick(): void {
      if (session.value !== null) session.value = tickPracticeSession(session.value, deps.monotonicNow())
      persistIfSettled()
    }

    function applyRecognition(event: PracticeRecognitionEvent): void {
      if (session.value !== null) session.value = applyPracticeRecognition(session.value, event, deps.monotonicNow())
      persistIfSettled()
    }

    function skip(): void {
      if (session.value !== null) session.value = skipCurrentChord(session.value, deps.monotonicNow())
      persistIfSettled()
    }

    function stop(): void {
      if (session.value?.finishedAtMs !== null) persistIfSettled()
      session.value = null
      activeRun = null
      persistAttemptedRunId = null
    }

    function loadHistory(query?: PracticeHistoryQuery): void {
      const result = deps.repository.load(query)
      historyRecords.value = result.records
      updateStoredValue(result.hasStoredValue, result.warning)
      storageWarning.value = result.warning ?? null
    }

    function clearHistory(): void {
      const result = deps.repository.clear()
      if (result.persisted) {
        historyRecords.value = []
        hasStoredValue.value = false
        storageWarning.value = null
      } else {
        storageWarning.value = result.warning ?? '练习历史未清空。'
      }
    }

    return {
      selectedPresetId,
      selectedPreset,
      session,
      phase,
      currentTarget,
      progress,
      metrics,
      suggestions,
      historyRecords,
      hasStoredValue,
      storageWarning,
      selectPreset,
      start,
      tick,
      applyRecognition,
      skip,
      stop,
      loadHistory,
      clearHistory,
    }
  })
}

export const usePracticeStore = createPracticeStore(defaultDependencies())
