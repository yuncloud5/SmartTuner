import { describe, expect, it } from 'vitest'
import {
  PRACTICE_HISTORY_STORAGE_KEY,
  createPracticeHistoryRepository,
  type StorageLike,
} from './history'
import type { PracticeHistoryRecord } from './types'

class MemoryStorage implements StorageLike {
  readonly values = new Map<string, string>()
  getItem(key: string): string | null { return this.values.get(key) ?? null }
  setItem(key: string, value: string): void { this.values.set(key, value) }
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
      { targetIndex: 0, targetLabel: 'C_major', status: 'success', durationMs: 500, errorCount: 0 },
      { targetIndex: 1, targetLabel: 'G_major', status: 'skipped', durationMs: 500, errorCount: 0 },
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

  it('filters a single invalid record but repairs it alongside the next valid append', () => {
    const storage = new MemoryStorage()
    storage.setItem(PRACTICE_HISTORY_STORAGE_KEY, JSON.stringify({
      version: 1,
      records: [record('valid', 2), { ...record('bad', 3), attempts: [] }],
    }))
    const repository = createPracticeHistoryRepository(storage)
    expect(repository.load()).toMatchObject({ records: [expect.objectContaining({ id: 'valid' })], warning: expect.any(String) })
    const appended = repository.append(record('new', 4))
    expect(appended).toMatchObject({ persisted: true })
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
})
