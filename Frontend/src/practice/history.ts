import { calculatePracticeMetricsFromAttempts } from './scoring'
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
const FLOAT_TOLERANCE = 1e-6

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
  /** True only when getItem returned an actual raw string that clear() can remove. */
  readonly hasStoredValue: boolean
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

type Parsed<T> = { readonly value: T; readonly cleaned: boolean }
type ParseResult = {
  readonly records: readonly PracticeHistoryRecord[]
  readonly hasStoredValue: boolean
  readonly recoverable: boolean
  readonly needsRepair: boolean
  readonly warning?: string
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function hasOnlyKeys(value: Record<string, unknown>, keys: readonly string[]): boolean {
  return Object.keys(value).every((key) => keys.includes(key))
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isSafeNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function isFiniteNonNegative(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

function isPercentage(value: unknown): value is number {
  return isFiniteNonNegative(value) && value <= 100
}

function almostEqual(left: number, right: number): boolean {
  return Math.abs(left - right) <= FLOAT_TOLERANCE
}

function parsePreset(value: unknown): Parsed<PracticePreset> | null {
  if (!isObject(value)
    || !isNonEmptyString(value.id)
    || !isNonEmptyString(value.name)
    || (value.difficulty !== 'beginner' && value.difficulty !== 'advanced')
    || !Array.isArray(value.targets)
    || value.targets.length === 0
    || !value.targets.every(isNonEmptyString)) return null
  return {
    value: { id: value.id, name: value.name, difficulty: value.difficulty, targets: [...value.targets] },
    cleaned: !hasOnlyKeys(value, ['id', 'name', 'difficulty', 'targets']),
  }
}

function parseMetrics(value: unknown): Parsed<PracticeMetrics> | null {
  if (!isObject(value)
    || !isPercentage(value.completionRate)
    || !isPercentage(value.accuracyRate)
    || !Number.isSafeInteger(value.score) || !isPercentage(value.score)
    || !isSafeNonNegativeInteger(value.successfulTargets)
    || !isSafeNonNegativeInteger(value.timeoutOrSkippedTargets)
    || !isSafeNonNegativeInteger(value.totalErrors)
    || !isFiniteNonNegative(value.totalDurationMs)) return null
  return {
    value: {
      completionRate: value.completionRate,
      accuracyRate: value.accuracyRate,
      score: value.score,
      successfulTargets: value.successfulTargets,
      timeoutOrSkippedTargets: value.timeoutOrSkippedTargets,
      totalErrors: value.totalErrors,
      totalDurationMs: value.totalDurationMs,
    },
    cleaned: !hasOnlyKeys(value, [
      'completionRate', 'accuracyRate', 'score', 'successfulTargets',
      'timeoutOrSkippedTargets', 'totalErrors', 'totalDurationMs',
    ]),
  }
}

function parseAttempt(value: unknown, index: number, targetLabel: string): Parsed<PracticeHistoryAttempt> | null {
  if (!isObject(value)
    || value.targetIndex !== index
    || value.targetLabel !== targetLabel
    || (value.status !== 'success' && value.status !== 'timed_out' && value.status !== 'skipped')
    || !isFiniteNonNegative(value.startedAtOffsetMs)
    || !isFiniteNonNegative(value.completedAtOffsetMs)
    || !isFiniteNonNegative(value.durationMs)
    || !isSafeNonNegativeInteger(value.errorCount)
    || value.completedAtOffsetMs + FLOAT_TOLERANCE < value.startedAtOffsetMs
    || !almostEqual(value.durationMs, value.completedAtOffsetMs - value.startedAtOffsetMs)) return null
  return {
    value: {
      targetIndex: value.targetIndex,
      targetLabel: value.targetLabel,
      status: value.status,
      startedAtOffsetMs: value.startedAtOffsetMs,
      completedAtOffsetMs: value.completedAtOffsetMs,
      durationMs: value.durationMs,
      errorCount: value.errorCount,
    },
    cleaned: !hasOnlyKeys(value, [
      'targetIndex', 'targetLabel', 'status', 'startedAtOffsetMs', 'completedAtOffsetMs', 'durationMs', 'errorCount',
    ]),
  }
}

function parseSuggestion(value: unknown): Parsed<PracticeSuggestion> | null {
  if (!isObject(value)
    || (value.code !== 'practice-missed-target'
      && value.code !== 'practice-error-transition'
      && value.code !== 'practice-reduce-switch-gap'
      && value.code !== 'practice-increase-difficulty')
    || !isNonEmptyString(value.message)
    || (value.targetLabel !== null && !isNonEmptyString(value.targetLabel))) return null
  return {
    value: { code: value.code, message: value.message, targetLabel: value.targetLabel },
    cleaned: !hasOnlyKeys(value, ['code', 'message', 'targetLabel']),
  }
}

function metricsMatch(actual: PracticeMetrics, expected: PracticeMetrics): boolean {
  return actual.successfulTargets === expected.successfulTargets
    && actual.timeoutOrSkippedTargets === expected.timeoutOrSkippedTargets
    && actual.totalErrors === expected.totalErrors
    && actual.score === expected.score
    && almostEqual(actual.completionRate, expected.completionRate)
    && almostEqual(actual.accuracyRate, expected.accuracyRate)
    && almostEqual(actual.totalDurationMs, expected.totalDurationMs)
}

function parseRecord(value: unknown): Parsed<PracticeHistoryRecord> | null {
  if (!isObject(value)
    || !isNonEmptyString(value.id)
    || !isSafeNonNegativeInteger(value.startedAtEpochMs)
    || !isSafeNonNegativeInteger(value.completedAtEpochMs)
    || value.completedAtEpochMs < value.startedAtEpochMs
    || !Array.isArray(value.attempts)
    || !Array.isArray(value.suggestions)) return null
  const preset = parsePreset(value.preset)
  const metrics = parseMetrics(value.metrics)
  if (preset === null || metrics === null || value.attempts.length !== preset.value.targets.length) return null
  const attempts = value.attempts.map((attempt, index) => parseAttempt(attempt, index, preset.value.targets[index]))
  const suggestions = value.suggestions.map(parseSuggestion)
  if (attempts.some((attempt) => attempt === null) || suggestions.some((suggestion) => suggestion === null)) return null
  const canonicalAttempts = attempts as Parsed<PracticeHistoryAttempt>[]
  const canonicalSuggestions = suggestions as Parsed<PracticeSuggestion>[]
  if (!almostEqual(canonicalAttempts[0].value.startedAtOffsetMs, 0)
    || canonicalAttempts.some((attempt, index) => index > 0
      && attempt.value.startedAtOffsetMs + FLOAT_TOLERANCE < canonicalAttempts[index - 1].value.completedAtOffsetMs)) return null
  const totalDurationMs = canonicalAttempts[canonicalAttempts.length - 1].value.completedAtOffsetMs
  const expectedMetrics = calculatePracticeMetricsFromAttempts(
    canonicalAttempts.map((attempt) => attempt.value), totalDurationMs,
  )
  if (!metricsMatch(metrics.value, expectedMetrics)) return null
  return {
    value: {
      id: value.id,
      preset: preset.value,
      startedAtEpochMs: value.startedAtEpochMs,
      completedAtEpochMs: value.completedAtEpochMs,
      metrics: metrics.value,
      attempts: canonicalAttempts.map((attempt) => attempt.value),
      suggestions: canonicalSuggestions.map((suggestion) => suggestion.value),
    },
    cleaned: !hasOnlyKeys(value, [
      'id', 'preset', 'startedAtEpochMs', 'completedAtEpochMs', 'metrics', 'attempts', 'suggestions',
    ]) || preset.cleaned || metrics.cleaned || canonicalAttempts.some((attempt) => attempt.cleaned)
      || canonicalSuggestions.some((suggestion) => suggestion.cleaned),
  }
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
  if (raw === null) return { records: [], hasStoredValue: false, recoverable: true, needsRepair: false }
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return { records: [], hasStoredValue: true, recoverable: false, needsRepair: false, warning: '练习历史数据已损坏，未覆盖原有数据。' }
  }
  if (!isObject(parsed) || parsed.version !== HISTORY_VERSION || !Array.isArray(parsed.records)) {
    return { records: [], hasStoredValue: true, recoverable: false, needsRepair: false, warning: '练习历史版本无法识别，未覆盖原有数据。' }
  }
  const parsedRecords = parsed.records.map(parseRecord)
  const validRecords = parsedRecords.filter((record): record is Parsed<PracticeHistoryRecord> => record !== null)
  const sorted = sortNewest(validRecords.map((record) => record.value))
  const records = sorted.slice(0, MAX_HISTORY_RECORDS)
  const orderingChanged = records.some((record, index) => record !== validRecords[index]?.value)
  const needsRepair = !hasOnlyKeys(parsed, ['version', 'records'])
    || validRecords.length !== parsed.records.length
    || validRecords.some((record) => record.cleaned)
    || sorted.length !== validRecords.length
    || orderingChanged
    || sorted.length > MAX_HISTORY_RECORDS
  return {
    records,
    hasStoredValue: true,
    recoverable: true,
    needsRepair,
    warning: needsRepair ? '已清洗无效、重复或多余字段的练习历史记录。' : undefined,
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
      // A read exception is not evidence that a raw value exists and is resettable.
      return { records: [], hasStoredValue: false, recoverable: false, needsRepair: false, warning: storageWarning('读取') }
    }
  }

  return {
    load(query) {
      const result = read()
      return { records: applyQuery(result.records, query), hasStoredValue: result.hasStoredValue, warning: result.warning }
    },
    append(record) {
      const existing = read()
      const parsedRecord = parseRecord(record)
      if (parsedRecord === null) {
        return { records: existing.records, hasStoredValue: existing.hasStoredValue, persisted: false, warning: '练习历史记录不完整，未保存。' }
      }
      // Corrupt JSON or an unknown schema is intentionally preserved for recovery/debugging.
      if (!existing.recoverable) {
        return { records: existing.records, hasStoredValue: existing.hasStoredValue, persisted: false, warning: existing.warning }
      }
      const sameRecordExists = existing.records.some((item) => item.id === parsedRecord.value.id)
      if (sameRecordExists && !existing.needsRepair) {
        return { records: existing.records, hasStoredValue: existing.hasStoredValue, persisted: true, warning: existing.warning }
      }
      const records = sortNewest([
        ...(sameRecordExists ? existing.records : [parsedRecord.value, ...existing.records]),
      ]).slice(0, MAX_HISTORY_RECORDS)
      try {
        storage.setItem(key, JSON.stringify({ version: HISTORY_VERSION, records }))
        return { records, hasStoredValue: true, persisted: true, warning: existing.warning }
      } catch {
        return { records: existing.records, hasStoredValue: existing.hasStoredValue, persisted: false, warning: storageWarning('保存') }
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
