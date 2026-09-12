import { describe, expect, it } from 'vitest'
import {
  PRACTICE_HISTORY_STORAGE_KEY,
  createPracticeHistoryRepository,
  type StorageLike,
} from './history'
import type { PracticeHistoryRecord } from './types'

class MemoryStorage implements StorageLike {
  readonly values = new Map<string, string>()
  setCalls = 0
  getItem(key: string): string | null { return this.values.get(key) ?? null }
  setItem(key: string, value: string): void { this.setCalls += 1; this.values.set(key, value) }
  removeItem(key: string): void { this.values.delete(key) }
}

function record(id: string, completedAtEpochMs: number, presetId = 'four-chord-loop'): PracticeHistoryRecord {
  const targets = ['C_major', 'G_major']
  return {
    id,
    preset: { id: presetId, name: '循环', difficulty: 'beginner', targets },
    startedAtEpochMs: Math.max(0, completedAtEpochMs - 1_000),
    completedAtEpochMs,
    metrics: {
      completionRate: 50, accuracyRate: 50, score: 50, successfulTargets: 1,
      timeoutOrSkippedTargets: 1, totalErrors: 0, totalDurationMs: 1_000,
    },
    attempts: [
      { targetIndex: 0, targetLabel: 'C_major', status: 'success', startedAtOffsetMs: 0, completedAtOffsetMs: 500, durationMs: 500, errorCount: 0 },
      { targetIndex: 1, targetLabel: 'G_major', status: 'skipped', startedAtOffsetMs: 500, completedAtOffsetMs: 1_000, durationMs: 500, errorCount: 0 },
    ],
    suggestions: [{ code: 'practice-missed-target', message: '练习 G_major', targetLabel: 'G_major' }],
  }
}

describe('practice history repository', () => {
  it('sorts records, filters by preset, limits output, caps storage at 50, and deduplicates IDs', () => {
    const storage = new MemoryStorage()
    const repository = createPracticeHistoryRepository(storage)
    for (let index = 0; index < 55; index += 1) repository.append(record(`id-${index}`, index, index % 2 ? 'a' : 'b'))
    const loaded = repository.load()
    expect(loaded.records).toHaveLength(50)
    expect(loaded.records[0].id).toBe('id-54')
    expect(repository.load({ presetId: 'a', limit: 3 }).records.map((item) => item.id)).toEqual(['id-53', 'id-51', 'id-49'])
    const duplicate = repository.append(record('id-54', 54))
    expect(duplicate.records).toHaveLength(50)
    expect(duplicate.records.find((item) => item.id === 'id-54')?.preset.id).toBe('b')
  })

  it('safely reports corrupt JSON and unknown envelope versions without overwriting them on append', () => {
    const storage = new MemoryStorage()
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, '{bad')
    const repository = createPracticeHistoryRepository(storage)
    expect(repository.load()).toMatchObject({ records: [], warning: expect.any(String) })
    expect(repository.append(record('new', 1))).toMatchObject({ persisted: false, warning: expect.any(String) })
    expect(storage.getItem(PRACTICE_HISTORY_STORAGE_KEY)).toBe('{bad')

    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({ version: 2, records: [] }))
    expect(repository.append(record('new', 1))).toMatchObject({ persisted: false, warning: expect.any(String) })
  })

  it('reports whether a raw local value exists so callers can offer a destructive reset', () => {
    const storage = new MemoryStorage()
    const repository = createPracticeHistoryRepository(storage)
    expect(repository.load()).toMatchObject({ records: [], hasStoredValue: false })

    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, '{bad')
    expect(repository.load()).toMatchObject({ records: [], hasStoredValue: true, warning: expect.any(String) })
    expect(repository.append(record('new', 1))).toMatchObject({ persisted: false, hasStoredValue: true })

    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({ version: 2, records: [] }))
    expect(repository.load()).toMatchObject({ records: [], hasStoredValue: true, warning: expect.any(String) })
  })

  it('does not present a failed storage read as known resettable raw data', () => {
    const unavailable: StorageLike = {
      getItem: () => { throw new Error('SecurityError') },
      setItem: () => undefined,
      removeItem: () => undefined,
    }
    expect(createPracticeHistoryRepository(unavailable).load()).toMatchObject({
      records: [], hasStoredValue: false, warning: expect.any(String),
    })
  })

  it('repairs a single invalid record alongside the next append even when callers did not load first', () => {
    const storage = new MemoryStorage()
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({
      version: 1,
      records: [record('valid', 2), { ...record('bad', 3), attempts: [] }],
    }))
    const repository = createPracticeHistoryRepository(storage)
    const appended = repository.append(record('new', 4))
    expect(appended).toMatchObject({ persisted: true, warning: expect.any(String) })
    expect(repository.load().records.map((item) => item.id)).toEqual(['new', 'valid'])
  })

  it('converts storage quota/security failures into operation warnings without throwing', () => {
    const unavailable: StorageLike = {
      getItem: () => { throw new Error('SecurityError') },
      setItem: () => { throw new Error('QuotaExceededError') },
      removeItem: () => { throw new Error('SecurityError') },
    }
    const repository = createPracticeHistoryRepository(unavailable)
    expect(repository.load()).toMatchObject({ records: [], warning: expect.any(String) })
    expect(repository.append(record('new', 1))).toMatchObject({ persisted: false, warning: expect.any(String) })
    expect(repository.clear()).toMatchObject({ persisted: false, warning: expect.any(String) })
  })

  it('recomputes all persisted metrics and accepts finite fractional monotonic durations', () => {
    const storage = new MemoryStorage()
    const inconsistent = { ...record('inconsistent', 2_000), metrics: {
      ...record('inconsistent', 2_000).metrics, completionRate: 99,
    } }
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({ version: 1, records: [inconsistent] }))
    expect(createPracticeHistoryRepository(storage).load()).toMatchObject({ records: [], warning: expect.any(String) })

    const baseFractional = record('fractional', 2_000)
    const fractional: PracticeHistoryRecord = {
      ...baseFractional,
      attempts: [
        { ...baseFractional.attempts[0], completedAtOffsetMs: 500.25, durationMs: 500.25 },
        { ...baseFractional.attempts[1], startedAtOffsetMs: 500.25, completedAtOffsetMs: 1_000.5, durationMs: 500.25 },
      ],
      metrics: { ...baseFractional.metrics, totalDurationMs: 1_000.5 },
    }
    const repository = createPracticeHistoryRepository(storage)
    expect(repository.append(fractional)).toMatchObject({ persisted: true })
    expect(repository.load().records[0]?.metrics.totalDurationMs).toBe(1_000.5)
  })

  it('whitelists loaded records and rewrites recoverable dirty data even for an existing id', () => {
    const storage = new MemoryStorage()
    const dirty = {
      ...record('same-id', 2_000),
      audio: 'never persist',
      preset: { ...record('same-id', 2_000).preset, deviceId: 'mic-1' },
      metrics: { ...record('same-id', 2_000).metrics, pcm: [1, 2] },
      attempts: record('same-id', 2_000).attempts.map((attempt) => ({ ...attempt, user: 'private' })),
      suggestions: record('same-id', 2_000).suggestions.map((suggestion) => ({ ...suggestion, identity: 'private' })),
    }
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({ version: 1, records: [dirty], user: 'private' }))
    const repository = createPracticeHistoryRepository(storage)
    const loaded = repository.load()
    expect(loaded).toMatchObject({ warning: expect.any(String) })
    expect(loaded.records[0]).not.toHaveProperty('audio')
    expect(loaded.records[0]?.preset).not.toHaveProperty('deviceId')
    const repaired = repository.append(record('same-id', 2_000))
    expect(repaired).toMatchObject({ persisted: true, warning: expect.any(String) })
    expect(storage.getItem(PRACTICE_HISTORY_STORAGE_KEY)).not.toContain('private')
    expect(storage.getItem(PRACTICE_HISTORY_STORAGE_KEY)).not.toContain('never persist')
  })

  it('repairs a pre-existing duplicate id envelope when an idempotent append arrives', () => {
    const storage = new MemoryStorage()
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({
      version: 1,
      records: [record('same-id', 2_000), record('same-id', 1_000)],
    }))
    storage.setCalls = 0
    const repository = createPracticeHistoryRepository(storage)
    expect(repository.load()).toMatchObject({
      records: [expect.objectContaining({ id: 'same-id' })], warning: expect.any(String),
    })
    const appended = repository.append(record('same-id', 2_000))
    expect(appended).toMatchObject({ persisted: true, warning: expect.any(String) })
    expect(storage.setCalls).toBe(1)
    expect(JSON.parse(storage.getItem(PRACTICE_HISTORY_STORAGE_KEY)!).records).toHaveLength(1)
  })
})
