import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Chord from './Chord.vue'
import { useChordStore } from '@/stores/chord'
import type {
  ChordRecognizedResponse,
  ChordRejectedResponse,
  ChordWebSocketResponse,
} from '@/types/chord'

const harness = vi.hoisted(() => ({
  microphones: [] as Array<{
    start: ReturnType<typeof vi.fn>
    stop: ReturnType<typeof vi.fn>
    emitFrame: (frame: Float32Array) => void
  }>,
  sockets: [] as Array<{
    url: string
    connect: ReturnType<typeof vi.fn>
    close: ReturnType<typeof vi.fn>
    sendAudio: ReturnType<typeof vi.fn>
    emitMessage: (data: ChordWebSocketResponse) => void
    emitError: () => void
    emitRemoteClose: () => void
  }>,
  sampleRate: 48000,
  microphoneStart: 'resolve' as 'resolve' | 'pending' | 'reject',
  pendingStarts: [] as Array<{ resolve: (sampleRate: number) => void }>,
  microphoneStop: 'resolve' as 'resolve' | 'pending',
  pendingStops: [] as Array<{ resolve: () => void }>,
  socketConnect: 'resolve' as 'resolve' | 'pending',
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class {
    private frameCallback: ((frame: Float32Array) => void) | null = null
    start = vi.fn((callback: (frame: Float32Array) => void) => {
      this.frameCallback = callback
      if (harness.microphoneStart === 'reject') return Promise.reject(new Error('麦克风权限被拒绝'))
      if (harness.microphoneStart === 'pending') {
        return new Promise<number>((resolve) => harness.pendingStarts.push({ resolve }))
      }
      return Promise.resolve(harness.sampleRate)
    })
    stop = vi.fn(() => {
      if (harness.microphoneStop === 'pending') {
        return new Promise<void>((resolve) => harness.pendingStops.push({ resolve }))
      }
      return Promise.resolve()
    })
    emitFrame = (frame: Float32Array) => this.frameCallback?.(frame)
    constructor() { harness.microphones.push(this) }
  },
}))

vi.mock('@/api/chord_websocket', () => ({
  ChordWebSocket: class {
    readonly url: string
    private messageCallback: ((data: ChordWebSocketResponse) => void) | null = null
    private errorCallback: (() => void) | null = null
    private closeCallback: (() => void) | null = null
    private rejectConnect: ((error: Error) => void) | null = null
    connect = vi.fn(() => {
      if (harness.socketConnect === 'pending') {
        return new Promise<void>((_resolve, reject) => { this.rejectConnect = reject })
      }
      return Promise.resolve()
    })
    close = vi.fn(() => {
      this.rejectConnect?.(new Error('和弦识别连接已在建立前关闭'))
      this.rejectConnect = null
    })
    sendAudio = vi.fn()
    onMessage = (callback: (data: ChordWebSocketResponse) => void) => { this.messageCallback = callback }
    onError = (callback: () => void) => { this.errorCallback = callback }
    onClose = (callback: () => void) => { this.closeCallback = callback }
    emitMessage = (data: ChordWebSocketResponse) => this.messageCallback?.(data)
    emitError = () => this.errorCallback?.()
    emitRemoteClose = () => this.closeCallback?.()
    constructor(url: string) { this.url = url; harness.sockets.push(this) }
  },
}))

const stableC: ChordRecognizedResponse = {
  recognized: true,
  silence: false,
  signal_state: 'stable',
  stability: 1,
  sample_count: 3,
  clear_display: false,
  label: 'C_major',
  root: 'C',
  quality: 'major',
  confidence: 0.82,
  similarity: 0.9,
  margin: 0.2,
  chord_tone_ratio: 0.91,
  candidates: [{ label: 'C_major', root: 'C', quality: 'major', similarity: 0.9, chord_tone_ratio: 0.91 }],
  rejection_reason: '',
  analysis_window_size: 12288,
  analysis_time_ms: 2.1,
}

const unstableG: ChordRecognizedResponse = {
  ...stableC,
  signal_state: 'unstable',
  stability: 0.33,
  sample_count: 1,
  label: 'G_minor',
  root: 'G',
  quality: 'minor',
  confidence: 0.7,
  candidates: [{ label: 'G_minor', root: 'G', quality: 'minor', similarity: 0.8, chord_tone_ratio: 0.8 }],
}

function mountChord(existingPinia?: Pinia): VueWrapper {
  const pinia = existingPinia ?? createPinia()
  setActivePinia(pinia)
  return mount(Chord, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: { template: '<a><slot /></a>' },
        ElButton: { template: '<button v-bind="$attrs"><slot /></button>' },
      },
    },
  })
}

async function start(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}

describe('Chord view lifecycle and stable-display policy', () => {
  beforeEach(() => {
    vi.unstubAllEnvs()
    harness.microphones.length = 0
    harness.sockets.length = 0
    harness.pendingStarts.length = 0
    harness.pendingStops.length = 0
    harness.sampleRate = 48000
    harness.microphoneStart = 'resolve'
    harness.microphoneStop = 'resolve'
    harness.socketConnect = 'resolve'
  })

  it('validates backend configuration before requesting microphone access', async () => {
    vi.stubEnv('VITE_BACKEND_WS_ORIGIN', 'http://localhost:18000')
    const wrapper = mountChord()

    await start(wrapper)

    expect(wrapper.text()).toContain('VITE_BACKEND_WS_ORIGIN')
    expect(harness.microphones).toHaveLength(0)
  })

  it('uses the actual sample rate and forwards microphone frames', async () => {
    const wrapper = mountChord()
    await start(wrapper)
    const frame = new Float32Array([0.5, -0.2])
    harness.microphones[0].emitFrame(frame)

    expect(harness.sockets[0].url).toBe('ws://localhost:8000/ws/chord?sample_rate=48000')
    expect(harness.sockets[0].sendAudio).toHaveBeenCalledWith(frame)
    expect(wrapper.text()).toContain('停止识别')
  })

  it('updates the main chord only when a new label becomes stable', async () => {
    const wrapper = mountChord()
    const store = useChordStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableC)
    await flushPromises()

    expect(wrapper.text()).toContain('C 大三和弦')
    expect(wrapper.text()).toContain('82.0%')

    harness.sockets[0].emitMessage(unstableG)
    await flushPromises()
    expect(store.label).toBe('C_major')
    expect(wrapper.text()).toContain('候选：G 小三和弦')
    expect(wrapper.text()).toContain('C 大三和弦')

    harness.sockets[0].emitMessage({ ...unstableG, signal_state: 'stable', stability: 0.6, sample_count: 3 })
    await flushPromises()
    expect(store.label).toBe('G_minor')
    expect(wrapper.text()).toContain('G 小三和弦')
  })

  it('preserves a stable chord through a short rejection and clears on request', async () => {
    const wrapper = mountChord()
    const store = useChordStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableC)
    const ambiguous: ChordRejectedResponse = {
      ...stableC,
      recognized: false,
      signal_state: 'unstable',
      label: null,
      root: null,
      quality: null,
      confidence: 0.4,
      candidates: [],
      rejection_reason: 'ambiguous',
    }

    harness.sockets[0].emitMessage(ambiguous)
    await flushPromises()
    expect(store.label).toBe('C_major')
    expect(wrapper.text()).toContain('信号尚未形成可靠和弦')

    harness.sockets[0].emitMessage({ ...ambiguous, clear_display: true })
    await flushPromises()
    expect(store.label).toBe('')
    expect(wrapper.text()).toContain('未形成稳定和弦')
  })

  it('cleans up backend errors and unexpected closes with actionable messages', async () => {
    const wrapper = mountChord()
    await start(wrapper)
    harness.sockets[0].emitMessage({ error: '输入格式无效' })
    await flushPromises()

    expect(wrapper.text()).toContain('输入格式无效')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()

    await start(wrapper)
    harness.sockets[1].emitRemoteClose()
    await flushPromises()
    expect(wrapper.text()).toContain('和弦识别连接已意外断开')
    expect(harness.microphones[1].stop).toHaveBeenCalledOnce()
  })

  it('user stop resets display and releases both resources', async () => {
    const wrapper = mountChord()
    const store = useChordStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableC)

    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(store.isReady).toBe(false)
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })

  it('does not create a late socket after unmount during microphone startup', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountChord()
    await wrapper.get('button').trigger('click')
    wrapper.unmount()
    await flushPromises()

    harness.pendingStarts[0].resolve(48000)
    await flushPromises()

    expect(harness.sockets).toHaveLength(0)
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
  })

  it('settles a pending socket connection and cleans up when unmounted', async () => {
    harness.socketConnect = 'pending'
    const wrapper = mountChord()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(harness.sockets).toHaveLength(1)

    wrapper.unmount()
    await flushPromises()

    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })

  it('old delayed cleanup cannot reset a newer view using the same store', async () => {
    const pinia = createPinia()
    const first = mountChord(pinia)
    await start(first)
    harness.sockets[0].emitMessage(stableC)
    harness.microphoneStop = 'pending'

    first.unmount()
    await flushPromises()
    expect(harness.pendingStops).toHaveLength(1)

    harness.microphoneStop = 'resolve'
    const second = mountChord(pinia)
    await start(second)
    harness.sockets[1].emitMessage({
      ...unstableG,
      signal_state: 'stable',
      stability: 0.6,
      sample_count: 3,
    })
    await flushPromises()
    expect(useChordStore().label).toBe('G_minor')

    harness.pendingStops[0].resolve()
    await flushPromises()

    expect(useChordStore().label).toBe('G_minor')
  })

  it('ignores duplicate start clicks and surfaces microphone rejection', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountChord()
    const button = wrapper.get('button')
    await button.trigger('click')
    await button.trigger('click')
    expect(harness.microphones).toHaveLength(1)

    wrapper.unmount()
    harness.pendingStarts[0].resolve(48000)
    await flushPromises()

    harness.microphoneStart = 'reject'
    const rejectedWrapper = mountChord()
    await start(rejectedWrapper)
    expect(rejectedWrapper.text()).toContain('麦克风权限被拒绝')
    expect(harness.sockets).toHaveLength(0)
  })
})
