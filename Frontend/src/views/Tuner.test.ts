import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Tuner from './Tuner.vue'
import { useTunerStore } from '@/stores/tuner'
import type { WebSocketResponse } from '@/types/tuner'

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
    isConnected: ReturnType<typeof vi.fn>
    emitMessage: (data: WebSocketResponse) => void
    emitOpen: () => void
    emitError: (event?: Event) => void
    emitClose: () => void
  }>,
  sampleRate: 48000,
  microphoneStart: 'resolve' as 'resolve' | 'pending' | 'reject',
  pendingStarts: [] as Array<{
    resolve: (sampleRate: number) => void
    reject: (error: Error) => void
  }>,
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class {
    private frameCallback: ((frame: Float32Array) => void) | null = null
    start = vi.fn((callback: (frame: Float32Array) => void) => {
      this.frameCallback = callback
      if (harness.microphoneStart === 'reject') {
        return Promise.reject(new Error('麦克风权限被拒绝'))
      }
      if (harness.microphoneStart === 'pending') {
        return new Promise<number>((resolve, reject) => {
          harness.pendingStarts.push({ resolve, reject })
        })
      }
      return Promise.resolve(harness.sampleRate)
    })
    stop = vi.fn().mockResolvedValue(undefined)
    emitFrame = (frame: Float32Array) => this.frameCallback?.(frame)

    constructor() {
      harness.microphones.push(this)
    }
  },
}))

vi.mock('@/api/websocket', () => ({
  TunerWebSocket: class {
    readonly url: string
    private openCallback: (() => void) | null = null
    private messageCallback: ((data: WebSocketResponse) => void) | null = null
    private errorCallback: ((event: Event) => void) | null = null
    private closeCallback: (() => void) | null = null
    private connected = false
    connect = vi.fn(async () => {
      this.connected = true
      this.openCallback?.()
    })
    close = vi.fn(() => {
      this.connected = false
    })
    sendAudio = vi.fn()
    isConnected = vi.fn(() => this.connected)
    onOpen = (callback: () => void) => { this.openCallback = callback }
    onMessage = (callback: (data: WebSocketResponse) => void) => { this.messageCallback = callback }
    onError = (callback: (event: Event) => void) => { this.errorCallback = callback }
    onClose = (callback: () => void) => { this.closeCallback = callback }
    emitMessage = (data: WebSocketResponse) => this.messageCallback?.(data)
    emitOpen = () => this.openCallback?.()
    emitError = (event = new Event('error')) => this.errorCallback?.(event)
    emitClose = () => {
      this.connected = false
      this.closeCallback?.()
    }

    constructor(url: string) {
      this.url = url
      harness.sockets.push(this)
    }
  },
}))

const stableResult = {
  silence: false,
  signal_state: 'stable',
  stability: 0.98,
  sample_count: 4,
  frequency: 440,
  note: 'A4',
  target_note: 'A4',
  target_frequency: 440,
  cents_error: 0,
  status: 'in_tune',
  string_index: 1,
  midi_note: 69,
} as const

const unstableResult = {
  ...stableResult,
  signal_state: 'unstable',
  stability: 0.25,
  sample_count: 1,
  frequency: 466.16,
  note: 'A#4',
  midi_note: 70,
} as const

function mountTuner(): VueWrapper {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Tuner, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: { template: '<a><slot /></a>' },
        ElButton: { template: '<button v-bind="$attrs"><slot /></button>' },
        ElAlert: { template: '<div><slot /></div>' },
        NoteDisplay: { template: '<div data-test="note-display" />' },
        PitchMeter: { template: '<div data-test="pitch-meter" />' },
      },
    },
  })
}

async function start(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}

describe('Tuner view lifecycle', () => {
  beforeEach(() => {
    vi.unstubAllEnvs()
    harness.microphones.length = 0
    harness.sockets.length = 0
    harness.pendingStarts.length = 0
    harness.sampleRate = 48000
    harness.microphoneStart = 'resolve'
    localStorage.clear()
  })

  it('shows an invalid backend origin before acquiring the microphone', async () => {
    vi.stubEnv('VITE_BACKEND_WS_ORIGIN', 'http://localhost:18000')
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = mountTuner()

    await start(wrapper)

    expect(wrapper.text()).toContain('VITE_BACKEND_WS_ORIGIN')
    expect(harness.microphones).toHaveLength(0)
    expect(harness.sockets).toHaveLength(0)
    consoleError.mockRestore()
  })

  it('starts capture, connects with the actual sample rate, and forwards frames', async () => {
    const wrapper = mountTuner()

    await start(wrapper)
    const frame = new Float32Array([0.1, -0.2])
    harness.microphones[0].emitFrame(frame)

    expect(harness.microphones).toHaveLength(1)
    expect(harness.sockets).toHaveLength(1)
    expect(harness.sockets[0].url).toBe('ws://localhost:8000/ws/tuner?sample_rate=48000')
    expect(harness.sockets[0].sendAudio).toHaveBeenCalledWith(frame)
    expect(wrapper.text()).toContain('停止调音')
  })

  it('applies stable, unstable, and debounced silence responses to Pinia state', async () => {
    const wrapper = mountTuner()
    const store = useTunerStore()
    await start(wrapper)

    harness.sockets[0].emitMessage(stableResult)
    expect(store.note).toBe('A4')
    expect(store.midi_note).toBe(69)
    expect(store.signalState).toBe('stable')

    harness.sockets[0].emitMessage(unstableResult)
    expect(store.note).toBe('A4')
    expect(store.midi_note).toBe(69)
    expect(store.signalState).toBe('unstable')
    expect(store.stability).toBe(0.25)

    harness.sockets[0].emitMessage({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    })
    expect(store.note).toBe('A4')
    expect(store.signalState).toBe('silence')

    harness.sockets[0].emitMessage({
      silence: true,
      signal_state: 'silence',
      clear_display: true,
    })
    expect(store.note).toBe('')
    expect(store.isSilence).toBe(true)
  })

  it('shows a backend error and releases both resources', async () => {
    const wrapper = mountTuner()
    await start(wrapper)

    harness.sockets[0].emitMessage({ error: '采样率无效，请重新启动' })
    await flushPromises()

    expect(wrapper.text()).toContain('采样率无效，请重新启动')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('开始调音')
  })

  it('shows a connection error and releases both resources', async () => {
    const wrapper = mountTuner()
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    await start(wrapper)

    harness.sockets[0].emitError()
    await flushPromises()

    expect(wrapper.text()).toContain('连接失败，请检查后端服务是否运行')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('开始调音')
    consoleError.mockRestore()
  })

  it('user stop closes resources, resets the store, and leaves the session stopped', async () => {
    const wrapper = mountTuner()
    const store = useTunerStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableResult)

    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(store.isSilence).toBe(true)
    expect(store.note).toBe('')
    expect(harness.sockets).toHaveLength(1)
    expect(wrapper.text()).toContain('开始调音')
  })

  it('keeps an interrupted session active until the user stops its pending reconnect', async () => {
    const wrapper = mountTuner()
    await start(wrapper)
    const currentSocket = harness.sockets[0]

    currentSocket.emitClose()
    await flushPromises()

    expect(wrapper.text()).toContain('连接中断，正在自动重连')
    expect(wrapper.text()).toContain('停止调音')

    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(currentSocket.close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(harness.sockets).toHaveLength(1)
    expect(harness.microphones).toHaveLength(1)
    expect(wrapper.text()).toContain('开始调音')
  })

  it('releases resources when unmounted', async () => {
    const wrapper = mountTuner()
    await start(wrapper)

    wrapper.unmount()
    await flushPromises()

    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })

  it('does not create a session when pending microphone startup resolves after unmount', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountTuner()

    await wrapper.get('button').trigger('click')
    wrapper.unmount()
    await flushPromises()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()

    harness.pendingStarts[0].resolve(48000)
    await flushPromises()

    expect(harness.sockets).toHaveLength(0)
    // The first stop happens while permission is pending; the second releases
    // resources that may have been acquired immediately before start resolved.
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
  })

  it('ignores stale callbacks from a stopped session after a later session starts', async () => {
    const wrapper = mountTuner()
    const store = useTunerStore()
    await start(wrapper)
    const staleSocket = harness.sockets[0]

    await wrapper.get('button').trigger('click')
    await flushPromises()
    await start(wrapper)
    const currentSocket = harness.sockets[1]
    currentSocket.emitMessage(stableResult)

    staleSocket.emitOpen()
    staleSocket.emitMessage(unstableResult)
    staleSocket.emitError()
    staleSocket.emitClose()
    await flushPromises()

    expect(store.note).toBe('A4')
    expect(store.signalState).toBe('stable')
    expect(harness.microphones[1].stop).not.toHaveBeenCalled()
    expect(currentSocket.close).not.toHaveBeenCalled()
    expect(wrapper.find('.error-message').exists()).toBe(false)
    expect(wrapper.text()).toContain('停止调音')
  })

  it('ignores duplicate start clicks while microphone startup is pending', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountTuner()
    const button = wrapper.get('button')

    await button.trigger('click')
    await button.trigger('click')

    expect(harness.microphones).toHaveLength(1)
    expect(harness.pendingStarts).toHaveLength(1)

    harness.pendingStarts[0].resolve(48000)
    await flushPromises()
    expect(harness.sockets).toHaveLength(1)
  })
})
