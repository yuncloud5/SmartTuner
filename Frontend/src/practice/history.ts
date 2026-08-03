import type {
  PracticeHistoryAttempt,
  PracticeHistoryRecord,
  PracticeMetrics,
  PracticePreset,
  PracticeSuggestion,
} from './types'

export const PRACTICE_HISTORY_STORAGE_KEY = 'smarttuner.practice.history.v1'
const HISTORY_VERSION = 1
const MAX_HISTORY_RECORDS = 50

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface PracticeHistoryQuery {
  readonly presetId?: string
  readonly limit?: number
}

export interface PracticeHistoryReadResult {
  readonly records: readonly PracticeHistoryRecord[]
  readonly warning?: string
}

export interface PracticeHistoryAppendResult extends PracticeHistoryReadResult {
  readonly persisted: boolean
}

export interface PracticeHistoryClearResult {
  readonly persisted: boolean
  readonly warning?: string
}

export interface PracticeHistoryRepository {
  load(query?: PracticeHistoryQuery): PracticeHistoryReadResult
  append(record: PracticeHistoryRecord): PracticeHistoryAppendResult
  clear(): PracticeHistoryClearResult
}

type ParseResult = {
  readonly records: readonly PracticeHistoryRecord[]
  readonly recoverable: boolean
  readonly warning?: string
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function isPercentage(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
}

function isDifficulty(value: unknown): value is PracticePreset['difficulty'] {
  return value === 'beginner' || value === 'advanced'
}

function isPreset(value: unknown): value is PracticePreset {
  return isObject(value)
    && isNonEmptyString(value.id)
    && isNonEmptyString(value.name)
    && isDifficulty(value.difficulty)
    && Array.isArray(value.targets)
    && value.targets.length > 0
    && value.targets.every(isNonEmptyString)
}

function isMetrics(value: unknown): value is PracticeMetrics {
  return isObject(value)
    && isPercentage(value.completionRate)
    && isPercentage(value.accuracyRate)
    && isPercentage(value.score)
    && isNonNegativeInteger(value.successfulTargets)
    && isNonNegativeInteger(value.timeoutOrSkippedTargets)
    && isNonNegativeInteger(value.totalErrors)
    && isNonNegativeInteger(value.totalDurationMs)
}

function isAttempt(value: unknown, index: number, targetLabel: string): value is PracticeHistoryAttempt {
  return isObject(value)
    && value.targetIndex === index
    && value.targetLabel === targetLabel
    && (value.status === 'success' || value.status === 'timed_out' || value.status === 'skipped')
    && isNonNegativeInteger(value.durationMs)
    && isNonNegativeInteger(value.errorCount)
}

function isSuggestion(value: unknown): value is PracticeSuggestion {
  return isObject(value)
    && (value.code === 'practice-missed-target'
      || value.code === 'practice-error-transition'
      || value.code === 'practice-reduce-switch-gap'
      || value.code === 'practice-increase-difficulty')
    && isNonEmptyString(value.message)
    && (value.targetLabel === null || isNonEmptyString(value.targetLabel))
}

function isHistoryRecord(value: unknown): value is PracticeHistoryRecord {
  if (!isObject(value)) return false
  const preset = value.preset
  const attempts = value.attempts
  if (!isNonEmptyString(value.id)
    || !isPreset(preset)
    || !isNonNegativeInteger(value.startedAtEpochMs)
    || !isNonNegativeInteger(value.completedAtEpochMs)
    || value.completedAtEpochMs < value.startedAtEpochMs
    || !isMetrics(value.metrics)
    || !Array.isArray(attempts)
    || attempts.length !== preset.targets.length
    || !attempts.every((attempt, index) => isAttempt(attempt, index, preset.targets[index]))
    || !Array.isArray(value.suggestions)
    || !value.suggestions.every(isSuggestion)) return false

  const validatedAttempts = attempts as PracticeHistoryAttempt[]
  const successfulTargets = validatedAttempts.filter((attempt) => attempt.status === 'success').length
  const timeoutOrSkippedTargets = validatedAttempts.filter((attempt) => (
    attempt.status === 'timed_out' || attempt.status === 'skipped'
  )).length
  const totalErrors = validatedAttempts.reduce((sum, attempt) => sum + attempt.errorCount, 0)
  return value.metrics.successfulTargets === successfulTargets
    && value.metrics.timeoutOrSkippedTargets === timeoutOrSkippedTargets
    && value.metrics.totalErrors === totalErrors
}

function sortNewest(records: readonly PracticeHistoryRecord[]): PracticeHistoryRecord[] {
  const seenIds = new Set<string>()
  return [...records]
    .sort((left, right) => right.completedAtEpochMs - left.completedAtEpochMs)
    .filter((record) => {
      if (seenIds.has(record.id)) return false
      seenIds.add(record.id)
      return true
    })
}

function parseEnvelope(raw: string | null): ParseResult {
  if (raw === null) return { records: [], recoverable: true }
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return { records: [], recoverable: false, warning: '练习历史数据已损坏，未覆盖原有数据。' }
  }
  if (!isObject(parsed) || parsed.version !== HISTORY_VERSION || !Array.isArray(parsed.records)) {
    return { records: [], recoverable: false, warning: '练习历史版本无法识别，未覆盖原有数据。' }
  }
  const valid = parsed.records.filter(isHistoryRecord)
  const unique = sortNewest(valid)
  return {
    records: unique.slice(0, MAX_HISTORY_RECORDS),
    recoverable: true,
    warning: valid.length === parsed.records.length && unique.length === valid.length
      ? undefined
      : '已忽略一条无效或重复的练习历史记录。',
  }
}

function applyQuery(records: readonly PracticeHistoryRecord[], query?: PracticeHistoryQuery): readonly PracticeHistoryRecord[] {
  const filtered = query?.presetId === undefined
    ? records
    : records.filter((record) => record.preset.id === query.presetId)
  const limit = query?.limit
  return limit === undefined ? filtered : filtered.slice(0, Math.max(0, Math.floor(limit)))
}

function storageWarning(operation: string): string {
  return `练习历史${operation}失败；本次结果仍可在当前页面查看。`
}

export function createPracticeHistoryRepository(
  storage: StorageLike,
  key = PRACTICE_HISTORY_STORAGE_KEY,
): PracticeHistoryRepository {
  function read(): ParseResult {
    try {
      return parseEnvelope(storage.getItem(key))
    } catch {
      return { records: [], recoverable: false, warning: storageWarning('读取') }
    }
  }

  return {
    load(query) {
      const result = read()
      return { records: applyQuery(result.records, query), warning: result.warning }
    },
    append(record) {
      const existing = read()
      if (!isHistoryRecord(record)) {
        return { records: existing.records, persisted: false, warning: '练习历史记录不完整，未保存。' }
      }
      // Corrupt JSON or an unknown schema is intentionally preserved for recovery/debugging.
      if (!existing.recoverable) {
        return { records: existing.records, persisted: false, warning: existing.warning }
      }
      if (existing.records.some((item) => item.id === record.id)) {
        return { records: existing.records, persisted: true, warning: existing.warning }
      }
      const records = sortNewest([record, ...existing.records]).slice(0, MAX_HISTORY_RECORDS)
      try {
        storage.setItem(key, JSON.stringify({ version: HISTORY_VERSION, records }))
        return { records, persisted: true }
      } catch {
        return { records: existing.records, persisted: false, warning: storageWarning('保存') }
      }
    },
    clear() {
      try {
        storage.removeItem(key)
        return { persisted: true }
      } catch {
        return { persisted: false, warning: storageWarning('清空') }
      }
    },
  }
}
