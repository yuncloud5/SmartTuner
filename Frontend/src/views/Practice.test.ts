import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Practice from './Practice.vue'
import router from '@/router'
import { usePracticeStore } from '@/stores/practice'
import type { ChordAnalysisResponse } from '@/types/chord'
import { guitarHarness as harness, resetGuitarHarness } from '@/test/guitarTestHarness'

vi.mock('@/audio/microphone', async () => ({ MicrophoneCapture: (await import('@/test/guitarTestHarness')).MockMicrophone }))
vi.mock('@/audio/local/localGuitarAnalyzer', async () => ({ LocalGuitarAnalyzer: (await import('@/test/guitarTestHarness')).MockAnalyzer }))

const stable = (label: string): ChordAnalysisResponse => ({
  recognized: true, silence: false, signal_state: 'stable', stability: 1, sample_count: 3,
  clear_display: false, label, root: label.split('_')[0], quality: label.endsWith('_major') ? 'major' : 'minor',
  confidence: 0.9, similarity: 0.9, margin: 0.2, chord_tone_ratio: 0.9, candidates: [],
  rejection_reason: '', analysis_window_size: 12288, analysis_time_ms: 2,
})
const rejected: ChordAnalysisResponse = {
  recognized: false, silence: false, signal_state: 'unstable', stability: 0, sample_count: 0,
  clear_display: false, label: null, root: null, quality: null, confidence: 0, similarity: 0,
  margin: 0, chord_tone_ratio: 0, candidates: [], rejection_reason: 'ambiguous',
  analysis_window_size: 12288, analysis_time_ms: 2,
}
let monotonicNow = 0
async function advance(milliseconds: number): Promise<void> {
  for (let elapsed = 0; elapsed < milliseconds; elapsed += 100) {
    const step = Math.min(100, milliseconds - elapsed)
    monotonicNow += step
    await vi.advanceTimersByTimeAsync(step)
  }
}
function mountPractice(): VueWrapper {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Practice, { global: { plugins: [pinia], stubs: {
    RouterLink: { template: '<a><slot /></a>' },
    ElButton: { template: '<button v-bind="$attrs"><slot /></button>' },
  } } })
}
async function start(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('[data-testid="start-practice"]').trigger('click')
  await flushPromises()
}
async function recognizeTarget(index: number, label: string): Promise<void> {
  harness.analyzers[index].emitMessage(stable(label))
  await advance(250)
  harness.analyzers[index].emitMessage(stable(label))
  await advance(250)
  harness.analyzers[index].emitMessage(stable(label))
  await flushPromises()
}
async function completeFourChordLoop(wrapper: VueWrapper): Promise<void> {
  await start(wrapper)
  await advance(3000)
  for (const [index, label] of ['C_major', 'G_major', 'A_minor', 'F_major'].entries()) {
    await recognizeTarget(0, label)
    if (index < 3) await advance(700)
  }
}
describe('吉他本地练习页面', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-03T00:00:00Z'))
    monotonicNow = 0
    vi.spyOn(performance, 'now').mockImplementation(() => monotonicNow)
    localStorage.clear()
    resetGuitarHarness()
  })
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers() })
  it('注册吉他练习并展示预设及隐私说明', async () => {
    expect(router.getRoutes().some(route => route.path === '/practice/guitar')).toBe(true)
    const wrapper = mountPractice()
    expect(wrapper.text()).toContain('音频在浏览器本地识别')
    expect(wrapper.text()).toContain('C → G → Am → F')
    wrapper.unmount()
  })
  it('启动本地和弦分析后开始倒计时并传递采样帧', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    expect(harness.analyzers[0]).toMatchObject({ mode: 'chord', rate: 48000 })
    const frame = new Float32Array([0.2])
    harness.microphones[0].emitFrame(frame)
    expect(harness.analyzers[0].push).toHaveBeenCalledWith(frame)
    expect(wrapper.text()).toContain('倒计时')
    await advance(3000)
    expect(wrapper.text()).toContain('识别中')
    wrapper.unmount()
  })
  it('取消待授权请求并释放迟到的采集资源', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    await wrapper.get('[data-testid="cancel-connecting"]').trigger('click')
    harness.pendingStarts[0](48000)
    await flushPromises()
    expect(harness.analyzers).toHaveLength(0)
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
    expect(usePracticeStore().session).toBeNull()
    wrapper.unmount()
  })
  it('requires three stable windows and 500ms for C → G → Am → F, then renders final detail', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    harness.analyzers[0].emitMessage(stable('C_major'))
    await flushPromises()
    expect(wrapper.find('progress').attributes('aria-valuenow')).toBeDefined()
    await recognizeTarget(0, 'C_major')
    expect(wrapper.text()).toContain('当前和弦完成')
    await advance(700)
    await recognizeTarget(0, 'G_major')
    await advance(700)
    await recognizeTarget(0, 'A_minor')
    await advance(700)
    await recognizeTarget(0, 'F_major')
    await advance(700)
    expect(wrapper.text()).toContain('练习结束')
    expect(wrapper.text()).toContain('完成率')
    expect(wrapper.text()).toContain('逐和弦明细')
  })

  it('persists and detaches audio at final settlement while freezing the display through the 700 ms feedback', async () => {
    const wrapper = mountPractice()
    await completeFourChordLoop(wrapper)
    const store = usePracticeStore()
    const finalStatusText = wrapper.get('.practice-status').text()

    expect(store.session).toMatchObject({ phase: 'current_chord_completed', finishedAtMs: expect.any(Number) })
    expect(store.historyRecords).toHaveLength(1)
    expect(JSON.parse(localStorage.getItem('smarttuner.practice.history.v1')!).records).toHaveLength(1)
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.get('[data-testid="settling-practice"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-testid="start-practice"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="stop-practice"]').exists()).toBe(false)

    harness.analyzers[0].emitError()
    harness.analyzers[0].emitError()
    await flushPromises()
    expect(store.phase).toBe('current_chord_completed')
    expect(wrapper.find('.error').exists()).toBe(false)
    await advance(699)
    expect(wrapper.get('.practice-status').text()).toBe(finalStatusText)
    expect(store.historyRecords).toHaveLength(1)
    await advance(1)
    expect(store.phase).toBe('exercise_completed')
    expect(store.historyRecords).toHaveLength(1)
  })

  it('immediately settles, persists, and releases audio when a click skips the final target', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    for (let index = 0; index < 3; index += 1) {
      await wrapper.get('[data-testid="skip-chord"]').trigger('click')
      await advance(700)
    }
    const store = usePracticeStore()
    const tickSpy = vi.spyOn(store, 'tick')

    // No timer advance: the click's own event turn must settle history and release audio.
    await wrapper.get('[data-testid="skip-chord"]').trigger('click')
    expect(store.session).toMatchObject({ phase: 'current_chord_completed', finishedAtMs: expect.any(Number) })
    expect(store.historyRecords).toHaveLength(1)
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('练习已完成，正在生成结果。')

    harness.analyzers[0].emitError()
    harness.analyzers[0].emitError()
    await flushPromises()
    expect(store).toMatchObject({ phase: 'current_chord_completed', historyRecords: [expect.any(Object)] })
    expect(wrapper.find('.error').exists()).toBe(false)
    await advance(699)
    expect(store.phase).toBe('current_chord_completed')
    expect(tickSpy).toHaveBeenCalled()
    await advance(1)
    expect(store.phase).toBe('exercise_completed')
    expect(wrapper.text()).toContain('练习结束')
  })

  it('keeps an already-settled history record when the page unmounts during final feedback', async () => {
    const first = mountPractice()
    await completeFourChordLoop(first)
    expect(usePracticeStore().historyRecords).toHaveLength(1)
    first.unmount()
    await flushPromises()
    expect(usePracticeStore().session).toBeNull()

    const second = mountPractice()
    await flushPromises()
    expect(usePracticeStore().historyRecords).toHaveLength(1)
    expect(second.text()).toContain('四和弦循环')
  })

  it.each([
    '{bad',
    JSON.stringify({ version: 2, records: [] }),
  ])('offers a reset for unrecoverable stored history and lets a new run persist afterwards', async (raw) => {
    localStorage.setItem('smarttuner.practice.history.v1', raw)
    const wrapper = mountPractice()
    await flushPromises()
    expect(wrapper.get('[data-testid="history-warning"]').text()).toContain('练习历史')
    expect(wrapper.get('[data-testid="clear-history"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-testid="clear-history"]').trigger('click')
    await flushPromises()
    expect(localStorage.getItem('smarttuner.practice.history.v1')).toBeNull()

    await completeFourChordLoop(wrapper)
    expect(JSON.parse(localStorage.getItem('smarttuner.practice.history.v1')!).records).toHaveLength(1)
  })

  it('does not make the 100 ms status container a live region', () => {
    const wrapper = mountPractice()
    expect(wrapper.get('.practice-status').attributes('aria-live')).toBeUndefined()
    expect(wrapper.get('.practice-status').attributes('aria-atomic')).toBeUndefined()
    expect(wrapper.get('.practice-status h2').attributes('aria-live')).toBe('polite')
  })

  it('distinguishes skip from timeout and does not write history when the user stops', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    await wrapper.get('[data-testid="skip-chord"]').trigger('click')
    expect(wrapper.text()).toContain('已跳过')
    await advance(700)
    await advance(15_000)
    expect(wrapper.text()).toContain('超时')
    const tickSpy = vi.spyOn(usePracticeStore(), 'tick')
    await wrapper.get('[data-testid="stop-practice"]').trigger('click')
    await flushPromises()
    await advance(1_000)
    expect(usePracticeStore().historyRecords).toHaveLength(0)
    expect(tickSpy).not.toHaveBeenCalled()
  })

  it('stops the tick interval after unmounting an active practice', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    const store = usePracticeStore()
    const tickSpy = vi.spyOn(store, 'tick')
    wrapper.unmount()
    await flushPromises()
    await advance(1_000)
    expect(store.session).toBeNull()
    expect(tickSpy).not.toHaveBeenCalled()
  })

  it('releases all resources on completed session and preserves completed results if a retry cannot connect', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    for (const label of ['C_major', 'G_major', 'A_minor', 'F_major']) {
      await recognizeTarget(0, label)
      await advance(700)
    }
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    harness.microphoneStart = 'reject'
    await start(wrapper)
    expect(wrapper.text()).toContain('练习结束')
    expect(wrapper.text()).toContain('麦克风权限被拒绝')
  })

  it('loads local history in a new Pinia mount and exposes a storage warning', async () => {
    const first = mountPractice()
    await start(first)
    await advance(3_000)
    for (const label of ['C_major', 'G_major', 'A_minor', 'F_major']) {
      await recognizeTarget(0, label)
      await advance(700)
    }
    first.unmount()
    const second = mountPractice()
    expect(second.text()).toContain('最近练习')
    expect(second.text()).toContain('四和弦循环')
  })

  it('keeps visible history and renders the repository clear failure warning', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    for (const label of ['C_major', 'G_major', 'A_minor', 'F_major']) {
      await recognizeTarget(0, label)
      await advance(700)
    }
    expect(usePracticeStore().historyRecords).toHaveLength(1)
    const removeItemSpy = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('storage blocked')
    })
    await wrapper.get('.history-title button').trigger('click')
    await flushPromises()
    removeItemSpy.mockRestore()

    expect(usePracticeStore().historyRecords).toHaveLength(1)
    expect(wrapper.text()).toContain('练习历史清空失败')
    expect(wrapper.get('[data-testid="history-warning"]').attributes('role')).toBe('alert')
  })

  it('本地分析失败时停止练习并释放资源', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3000)
    const tickSpy = vi.spyOn(usePracticeStore(), 'tick')
    harness.analyzers[0].emitError()
    await flushPromises()
    expect(wrapper.text()).toContain('本地吉他识别失败')
    expect(usePracticeStore().phase).toBe('idle')
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    const count = tickSpy.mock.calls.length
    await advance(1000)
    expect(tickSpy).toHaveBeenCalledTimes(count)
    wrapper.unmount()
  })
  it('忽略上轮分析结果和不稳定结果', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await wrapper.get('[data-testid="stop-practice"]').trigger('click')
    await start(wrapper)
    await advance(3000)
    harness.analyzers[0].emitMessage(stable('C_major'))
    harness.analyzers[1].emitMessage(rejected)
    await flushPromises()
    expect(usePracticeStore().session?.correctHitCount).toBe(0)
    expect(wrapper.text()).toContain('不稳定')
    wrapper.unmount()
  })
})
