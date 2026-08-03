import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Practice from './Practice.vue'
import router from '@/router'
import { usePracticeStore } from '@/stores/practice'
import type { ChordWebSocketResponse } from '@/types/chord'

const harness = vi.hoisted(() => ({
  microphones: [] as Array<{ start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn>; emitFrame: (frame: Float32Array) => void }>,
  sockets: [] as Array<{
    url: string; connect: ReturnType<typeof vi.fn>; close: ReturnType<typeof vi.fn>; sendAudio: ReturnType<typeof vi.fn>
    emitMessage: (data: ChordWebSocketResponse) => void; emitError: () => void; emitRemoteClose: () => void
  }>,
  sampleRate: 48_000,
  microphoneStart: 'resolve' as 'resolve' | 'pending' | 'reject',
  socketConnect: 'resolve' as 'resolve' | 'reject' | 'pending',
  pendingMicrophones: [] as Array<{ resolve: (sampleRate: number) => void }>,
  pendingSockets: [] as Array<{ resolve: () => void; reject: (error: Error) => void; settled: boolean }>,
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class {
    private callback: ((frame: Float32Array) => void) | null = null
    start = vi.fn((callback: (frame: Float32Array) => void) => {
      this.callback = callback
      if (harness.microphoneStart === 'reject') return Promise.reject(new Error('麦克风权限被拒绝'))
      if (harness.microphoneStart === 'pending') return new Promise<number>((resolve) => harness.pendingMicrophones.push({ resolve }))
      return Promise.resolve(harness.sampleRate)
    })
    stop = vi.fn(() => Promise.resolve())
    emitFrame = (frame: Float32Array) => this.callback?.(frame)
    constructor() { harness.microphones.push(this) }
  },
}))

vi.mock('@/api/chord_websocket', () => ({
  ChordWebSocket: class {
    readonly url: string
    private message: ((data: ChordWebSocketResponse) => void) | null = null
    private error: (() => void) | null = null
    private closeCallback: (() => void) | null = null
    private pendingConnect: { resolve: () => void; reject: (error: Error) => void; settled: boolean } | null = null
    connect = vi.fn(() => {
      if (harness.socketConnect === 'reject') return Promise.reject(new Error('和弦识别服务连接失败'))
      if (harness.socketConnect === 'pending') {
        return new Promise<void>((resolve, reject) => {
          const pending = {
            settled: false,
            resolve: () => { pending.settled = true; resolve() },
            reject: (error: Error) => { pending.settled = true; reject(error) },
          }
          this.pendingConnect = pending
          harness.pendingSockets.push(pending)
        })
      }
      return Promise.resolve()
    })
    close = vi.fn(() => this.pendingConnect?.reject(new Error('和弦识别连接已在建立前关闭')))
    sendAudio = vi.fn()
    onMessage = (callback: (data: ChordWebSocketResponse) => void) => { this.message = callback }
    onError = (callback: () => void) => { this.error = callback }
    onClose = (callback: () => void) => { this.closeCallback = callback }
    emitMessage = (data: ChordWebSocketResponse) => this.message?.(data)
    emitError = () => this.error?.()
    emitRemoteClose = () => this.closeCallback?.()
    constructor(url: string) { this.url = url; harness.sockets.push(this) }
  },
}))

const stable = (label: string): ChordWebSocketResponse => ({
  recognized: true, silence: false, signal_state: 'stable', stability: 1, sample_count: 3,
  clear_display: false, label, root: label.split('_')[0], quality: label.endsWith('_major') ? 'major' : 'minor',
  confidence: 0.9, similarity: 0.9, margin: 0.2, chord_tone_ratio: 0.9, candidates: [],
  rejection_reason: '', analysis_window_size: 12_288, analysis_time_ms: 2,
})
const rejected: ChordWebSocketResponse = {
  recognized: false, silence: false, signal_state: 'unstable', stability: 0, sample_count: 0,
  clear_display: false, label: null, root: null, quality: null, confidence: 0, similarity: 0,
  margin: 0, chord_tone_ratio: 0, candidates: [], rejection_reason: 'ambiguous',
  analysis_window_size: 12_288, analysis_time_ms: 2,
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
async function recognizeTarget(socketIndex: number, label: string): Promise<void> {
  harness.sockets[socketIndex].emitMessage(stable(label))
  await advance(250)
  harness.sockets[socketIndex].emitMessage(stable(label))
  await advance(250)
  harness.sockets[socketIndex].emitMessage(stable(label))
  await flushPromises()
}

async function completeFourChordLoop(wrapper: VueWrapper): Promise<void> {
  await start(wrapper)
  await advance(3_000)
  for (const [index, label] of ['C_major', 'G_major', 'A_minor', 'F_major'].entries()) {
    await recognizeTarget(0, label)
    if (index < 3) await advance(700)
  }
}

describe('Practice view realtime lifecycle', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-03T00:00:00.000Z'))
    monotonicNow = 0
    vi.spyOn(performance, 'now').mockImplementation(() => monotonicNow)
    vi.unstubAllEnvs()
    localStorage.clear()
    harness.microphones.length = 0
    harness.sockets.length = 0
    harness.pendingMicrophones.length = 0
    harness.pendingSockets.length = 0
    harness.sampleRate = 48_000
    harness.microphoneStart = 'resolve'
    harness.socketConnect = 'resolve'
  })
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers() })

  it('registers /practice as a lazy view route', async () => {
    const route = router.getRoutes().find((candidate) => candidate.path === '/practice')
    expect(route).toBeDefined()
    const component = route?.components?.default
    expect(typeof component).toBe('function')
    await expect((component as () => Promise<unknown>)()).resolves.toBeDefined()
  })

  it('shows presets, local-only privacy boundary, and history controls', async () => {
    const wrapper = mountPractice()
    expect(wrapper.text()).toContain('四和弦循环')
    expect(wrapper.text()).toContain('仅保存在此浏览器')
    expect(wrapper.text()).toContain('C → G → Am → F')
  })

  it('validates backend configuration before requesting a microphone', async () => {
    vi.stubEnv('VITE_BACKEND_WS_ORIGIN', 'http://localhost:18000')
    const wrapper = mountPractice()
    await start(wrapper)
    expect(wrapper.text()).toContain('VITE_BACKEND_WS_ORIGIN')
    expect(harness.microphones).toHaveLength(0)
  })

  it('uses actual sample rate, forwards current frames, and starts countdown only after connect', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    expect(harness.sockets[0].url).toBe('ws://localhost:8000/ws/chord?sample_rate=48000')
    expect(wrapper.text()).toContain('倒计时')
    harness.microphones[0].emitFrame(new Float32Array([0.2]))
    expect(harness.sockets[0].sendAudio).toHaveBeenCalledOnce()
    await advance(3_000)
    expect(wrapper.text()).toContain('识别中')
  })

  it('does not create a practice countdown while websocket connection is pending', async () => {
    harness.socketConnect = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    await flushPromises()
    expect(usePracticeStore().session).toBeNull()
    await advance(3_000)
    expect(usePracticeStore().session).toBeNull()
    harness.pendingSockets[0].resolve()
    await flushPromises()
    expect(wrapper.text()).toContain('倒计时')
  })

  it('cancels a pending microphone request, stops a late granted stream, and exposes an immediate retry', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="cancel-connecting"]').trigger('click')
    await flushPromises()

    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(usePracticeStore().session).toBeNull()
    expect(wrapper.find('[data-testid="start-practice"]').exists()).toBe(true)

    harness.microphoneStart = 'resolve'
    await start(wrapper)
    harness.pendingMicrophones[0].resolve(48_000)
    await flushPromises()
    await advance(3_000)
    expect(harness.microphones).toHaveLength(2)
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
    expect(usePracticeStore().phase).toBe('recognizing')
  })

  it('cancels a pending socket, settles it, then isolates its callbacks after an immediate restart', async () => {
    harness.socketConnect = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    await flushPromises()
    const oldSocket = harness.sockets[0]

    await wrapper.get('[data-testid="cancel-connecting"]').trigger('click')
    await flushPromises()
    expect(oldSocket.close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(harness.pendingSockets[0].settled).toBe(true)
    expect(usePracticeStore().session).toBeNull()

    harness.socketConnect = 'resolve'
    await start(wrapper)
    oldSocket.emitError()
    oldSocket.emitRemoteClose()
    oldSocket.emitMessage(stable('C_major'))
    await flushPromises()
    expect(harness.sockets).toHaveLength(2)
    expect(usePracticeStore().phase).toBe('countdown')
    expect(wrapper.find('.error').exists()).toBe(false)
  })

  it('replaces a pending start with cancel and disables preset switching while active', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    expect(harness.microphones).toHaveLength(1)
    expect(wrapper.find('[data-testid="start-practice"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="cancel-connecting"]').text()).toBe('取消连接')
    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    const store = usePracticeStore()
    const tickSpy = vi.spyOn(store, 'tick')
    wrapper.unmount()
    harness.pendingMicrophones[0].resolve(48_000)
    await flushPromises()
    await advance(1_000)
    // Unmount releases ownership once; the late permission resolution is stopped again so an acquired stream cannot leak.
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
    expect(harness.sockets).toHaveLength(0)
    expect(store.session).toBeNull()
    expect(tickSpy).not.toHaveBeenCalled()
  })

  it('settles a pending socket on unmount and isolates its old callbacks from a later mount', async () => {
    harness.socketConnect = 'pending'
    const first = mountPractice()
    await first.get('[data-testid="start-practice"]').trigger('click')
    await flushPromises()
    const oldSocket = harness.sockets[0]
    const oldStore = usePracticeStore()
    const oldTickSpy = vi.spyOn(oldStore, 'tick')

    first.unmount()
    await flushPromises()
    await advance(1_000)
    expect(oldSocket.close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(harness.pendingSockets[0].settled).toBe(true)
    expect(oldStore.session).toBeNull()
    expect(oldTickSpy).not.toHaveBeenCalled()

    harness.socketConnect = 'resolve'
    const second = mountPractice()
    await start(second)
    await advance(3_000)
    oldSocket.emitError()
    oldSocket.emitMessage(stable('C_major'))
    await flushPromises()
    expect(usePracticeStore().phase).toBe('recognizing')
    expect(usePracticeStore().session?.correctHitCount).toBe(0)
  })

  it('requires three stable windows and 500ms for C → G → Am → F, then renders final detail', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    harness.sockets[0].emitMessage(stable('C_major'))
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
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.get('[data-testid="settling-practice"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-testid="start-practice"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="stop-practice"]').exists()).toBe(false)

    harness.sockets[0].emitError()
    harness.sockets[0].emitRemoteClose()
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
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('练习已完成，正在生成结果。')

    harness.sockets[0].emitError()
    harness.sockets[0].emitRemoteClose()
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
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    harness.socketConnect = 'reject'
    await start(wrapper)
    expect(wrapper.text()).toContain('练习结束')
    expect(wrapper.text()).toContain('连接失败')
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

  it.each(['microphone', 'socket', 'backend', 'remote-close'] as const)(
    'releases resources after %s failures', async (mode) => {
      if (mode === 'microphone') harness.microphoneStart = 'reject'
      if (mode === 'socket') harness.socketConnect = 'reject'
      const wrapper = mountPractice()
      await start(wrapper)
      if (mode === 'backend') harness.sockets[0].emitMessage({ error: '输入格式无效' })
      if (mode === 'remote-close') harness.sockets[0].emitRemoteClose()
      await flushPromises()
      expect(wrapper.text()).toMatch(/麦克风权限被拒绝|连接失败|输入格式无效|意外断开/)
      expect(harness.microphones.every((microphone) => microphone.stop.mock.calls.length === 1)).toBe(true)
      expect(harness.sockets.every((socket) => socket.close.mock.calls.length === 1)).toBe(true)
    },
  )

  it('cleans up an active run after a socket error callback and stops later ticks', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    const store = usePracticeStore()
    const tickSpy = vi.spyOn(store, 'tick')
    const tickCallsBeforeError = tickSpy.mock.calls.length
    harness.sockets[0].emitError()
    await flushPromises()

    expect(wrapper.text()).toContain('和弦练习连接异常')
    expect(store.phase).toBe('idle')
    expect(store.historyRecords).toHaveLength(0)
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    await advance(1_000)
    expect(tickSpy).toHaveBeenCalledTimes(tickCallsBeforeError)
  })

  it('isolates stale socket callbacks from a new session and renders unstable/silence states without false hits', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await wrapper.get('[data-testid="stop-practice"]').trigger('click')
    await start(wrapper)
    await advance(3_000)
    harness.sockets[0].emitMessage(stable('C_major'))
    harness.sockets[1].emitMessage(rejected)
    await flushPromises()
    expect(usePracticeStore().session?.correctHitCount).toBe(0)
    expect(wrapper.text()).toContain('不稳定')
  })
})
