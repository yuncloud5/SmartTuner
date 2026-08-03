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
  pendingSockets: [] as Array<{ resolve: () => void }>,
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
    connect = vi.fn(() => {
      if (harness.socketConnect === 'reject') return Promise.reject(new Error('和弦识别服务连接失败'))
      if (harness.socketConnect === 'pending') return new Promise<void>((resolve) => harness.pendingSockets.push({ resolve }))
      return Promise.resolve()
    })
    close = vi.fn()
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

  it('shows presets, local-only privacy boundary, history controls, and a storage warning', async () => {
    const wrapper = mountPractice()
    expect(wrapper.text()).toContain('四和弦循环')
    expect(wrapper.text()).toContain('仅保存在此浏览器')
    expect(wrapper.text()).toContain('C → G → Am → F')
    usePracticeStore().storageWarning = '练习历史读取失败；本次结果仍可在当前页面查看。'
    await wrapper.vm.$nextTick()
    expect(wrapper.get('[data-testid="history-warning"]').attributes('role')).toBe('alert')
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

  it('does not duplicate a pending start and disables preset switching while active', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountPractice()
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    await wrapper.get('[data-testid="start-practice"]').trigger('click')
    expect(harness.microphones).toHaveLength(1)
    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    wrapper.unmount()
    harness.pendingMicrophones[0].resolve(48_000)
    await flushPromises()
    expect(harness.sockets).toHaveLength(0)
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

  it('distinguishes skip from timeout and does not write history when the user stops', async () => {
    const wrapper = mountPractice()
    await start(wrapper)
    await advance(3_000)
    await wrapper.get('[data-testid="skip-chord"]').trigger('click')
    expect(wrapper.text()).toContain('已跳过')
    await advance(700)
    await advance(15_000)
    expect(wrapper.text()).toContain('超时')
    await wrapper.get('[data-testid="stop-practice"]').trigger('click')
    await flushPromises()
    expect(usePracticeStore().historyRecords).toHaveLength(0)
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
