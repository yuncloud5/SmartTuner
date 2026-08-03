import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPracticeHistoryRepository, type StorageLike } from '@/practice/history'
import { createPracticeStore } from './practice'

class MemoryStorage implements StorageLike {
  readonly values = new Map<string, string>()
  getItem(key: string): string | null { return this.values.get(key) ?? null }
  setItem(key: string, value: string): void { this.values.set(key, value) }
  removeItem(key: string): void { this.values.delete(key) }
}

const stable = (label: string) => ({ recognized: true, signalState: 'stable' as const, label })

describe('practice store', () => {
  let monotonic = 0
  let wallClock = 10_000
  let serial = 0
  let storage: MemoryStorage

  beforeEach(() => {
    setActivePinia(createPinia())
    monotonic = 0
    wallClock = 10_000
    serial = 0
    storage = new MemoryStorage()
  })

  function makeStore(storeId: string, targetStorage: StorageLike = storage) {
    return createPracticeStore({
      repository: createPracticeHistoryRepository(targetStorage),
      monotonicNow: () => monotonic,
      wallClockNow: () => wallClock,
      createId: () => `run-${++serial}`,
    }, storeId)()
  }

  function completeBySkipping(store: ReturnType<typeof makeStore>): void {
    store.start()
    monotonic = 3_000
    store.tick()
    for (let index = 0; index < 4; index += 1) {
      monotonic += 1_000
      store.skip()
      monotonic += 700
      store.tick()
    }
  }

  it('does not reset an active session or allow preset changes, but allows a new run after completion', () => {
    const store = makeStore('active-store')
    store.start()
    const first = store.session
    store.start()
    expect(store.session).toBe(first)
    expect(store.selectPreset('g-major-cadence')).toBe(false)
    completeBySkipping(store)
    expect(store.phase).toBe('exercise_completed')
    store.start()
    expect(store.phase).toBe('countdown')
    expect(store.selectedPresetId).toBe('four-chord-loop')
  })

  it('persists each completed session exactly once, restores it into a new store, and clamps backward wall time', () => {
    const store = makeStore('writer')
    store.start()
    monotonic = 3_000
    store.tick()
    wallClock = 9_000
    for (let index = 0; index < 4; index += 1) {
      monotonic += 1_000
      store.skip()
      monotonic += 700
      store.tick()
    }
    expect(store.historyRecords).toHaveLength(1)
    expect(store.historyRecords[0]).toMatchObject({ startedAtEpochMs: 10_000, completedAtEpochMs: 10_000 })
    store.tick()
    store.applyRecognition(stable('C_major'))
    expect(store.historyRecords).toHaveLength(1)
    const restored = makeStore('reader')
    restored.loadHistory()
    expect(restored.historyRecords.map((item) => item.id)).toEqual(['run-1'])
  })

  it('does not write incomplete work when stopped and clears its running identity', () => {
    const store = makeStore('stop-store')
    store.start()
    store.stop()
    expect(store).toMatchObject({ phase: 'idle', session: null, historyRecords: [] })
    store.start()
    monotonic = 3_000
    store.tick()
    expect(store.historyRecords).toEqual([])
  })

  it('keeps completed results and a visible warning when the storage write fails', () => {
    const failingStorage: StorageLike = {
      getItem: () => null,
      setItem: () => { throw new Error('QuotaExceededError') },
      removeItem: () => undefined,
    }
    const store = makeStore('failing-store', failingStorage)
    completeBySkipping(store)
    expect(store.phase).toBe('exercise_completed')
    expect(store.metrics?.score).toBe(0)
    expect(store.suggestions).not.toEqual([])
    expect(store.storageWarning).toEqual(expect.any(String))
    expect(store.historyRecords).toEqual([])
  })

  it('does not claim history was cleared when the remove operation fails', () => {
    const store = makeStore('clear-writer')
    completeBySkipping(store)
    const failingRemove: StorageLike = {
      getItem: storage.getItem.bind(storage),
      setItem: storage.setItem.bind(storage),
      removeItem: () => { throw new Error('SecurityError') },
    }
    const clearer = makeStore('clearer', failingRemove)
    clearer.loadHistory()
    clearer.clearHistory()
    expect(clearer.historyRecords).toHaveLength(1)
    expect(clearer.hasStoredValue).toBe(true)
    expect(clearer.storageWarning).toEqual(expect.any(String))
  })

  it('keeps reset availability through corrupt-history load and append failure, then resets and writes a new run', () => {
    storage.setItem('smarttuner.practice.history.v1', '{bad')
    const store = makeStore('corrupt-reset-store')
    store.loadHistory()
    expect(store).toMatchObject({ historyRecords: [], hasStoredValue: true, storageWarning: expect.any(String) })

    completeBySkipping(store)
    expect(store.hasStoredValue).toBe(true)
    expect(store.storageWarning).toEqual(expect.any(String))

    store.clearHistory()
    expect(store).toMatchObject({ historyRecords: [], hasStoredValue: false, storageWarning: null })
    expect(storage.getItem('smarttuner.practice.history.v1')).toBeNull()

    store.start()
    monotonic += 3_000
    store.tick()
    for (let index = 0; index < 4; index += 1) {
      monotonic += 1_000
      store.skip()
      if (index < 3) {
        monotonic += 700
        store.tick()
      }
    }
    expect(store.historyRecords).toHaveLength(1)
    expect(store.hasStoredValue).toBe(true)
  })

  it('persists exactly once at the final-settled boundary before the 700 ms feedback ends', () => {
    const repository = createPracticeHistoryRepository(storage)
    const appendSpy = vi.spyOn(repository, 'append')
    const store = createPracticeStore({
      repository,
      monotonicNow: () => monotonic,
      wallClockNow: () => wallClock,
      createId: () => `run-${++serial}`,
    }, 'final-settled-store')()

    store.start()
    monotonic = 3_000
    store.tick()
    for (let index = 0; index < 4; index += 1) {
      monotonic += 1_000
      store.skip()
      if (index < 3) {
        monotonic += 700
        store.tick()
      }
    }

    expect(store.session).toMatchObject({ phase: 'current_chord_completed', finishedAtMs: monotonic })
    expect(store.metrics).toBeNull()
    expect(store.historyRecords).toHaveLength(1)
    expect(appendSpy).toHaveBeenCalledTimes(1)
    monotonic += 699
    store.tick()
    expect(store.session?.totalDurationMs).toBe(store.historyRecords[0]?.metrics.totalDurationMs)
    expect(appendSpy).toHaveBeenCalledTimes(1)
    monotonic += 1
    store.tick()
    expect(store.phase).toBe('exercise_completed')
    expect(appendSpy).toHaveBeenCalledTimes(1)

    store.stop()
    expect(store).toMatchObject({ session: null, historyRecords: [expect.any(Object)] })
  })

  it('persists and restores fractional performance clock offsets', () => {
    const store = makeStore('fractional-writer')
    monotonic = 0.25
    store.start()
    monotonic = 3_000.25
    store.tick()
    for (let index = 0; index < 4; index += 1) {
      monotonic += 1_000.5
      store.skip()
      monotonic += 700.25
      store.tick()
    }
    expect(store.historyRecords).toHaveLength(1)
    expect(store.historyRecords[0]?.attempts[0]).toMatchObject({ startedAtOffsetMs: 0, durationMs: 1_000.5 })
    const restored = makeStore('fractional-reader')
    restored.loadHistory()
    expect(restored.historyRecords[0]?.metrics.totalDurationMs).toBe(store.metrics?.totalDurationMs)
  })
})
