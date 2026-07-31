import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Piano from './Piano.vue'
import { usePianoStore } from '@/stores/piano'
import type { PianoWebSocketResponse } from '@/types/piano'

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
    emitMessage: (data: PianoWebSocketResponse) => void
    emitError: (error?: Error | Event) => void
    emitRemoteClose: () => void
  }>,
  sampleRate: 44100,
  connectError: null as Error | null,
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class {
    private frameCallback: ((frame: Float32Array) => void) | null = null
    start = vi.fn((callback: (frame: Float32Array) => void) => {
      this.frameCallback = callback
      return Promise.resolve(harness.sampleRate)
    })
    stop = vi.fn().mockResolvedValue(undefined)
    emitFrame = (frame: Float32Array) => this.frameCallback?.(frame)

    constructor() {
      harness.microphones.push(this)
    }
  },
}))

vi.mock('@/api/piano_websocket', () => ({
  PianoWebSocket: class {
    readonly url: string
    private messageCallback: ((data: PianoWebSocketResponse) => void) | null = null
    private errorCallback: ((error: Error | Event) => void) | null = null
    private closeCallback: (() => void) | null = null
    connect = vi.fn(() => (
      harness.connectError
        ? Promise.reject(harness.connectError)
        : Promise.resolve()
    ))
    close = vi.fn()
    sendAudio = vi.fn()
    onMessage = (callback: (data: PianoWebSocketResponse) => void) => { this.messageCallback = callback }
    onError = (callback: (error: Error | Event) => void) => { this.errorCallback = callback }
    onClose = (callback: () => void) => { this.closeCallback = callback }
    emitMessage = (data: PianoWebSocketResponse) => this.messageCallback?.(data)
    emitError = (error: Error | Event = new Event('error')) => this.errorCallback?.(error)
    emitRemoteClose = () => this.closeCallback?.()

    constructor(url: string) {
      this.url = url
      harness.sockets.push(this)
    }
  },
}))

const stableResult = {
  silence: false,
  signal_state: 'stable',
  stability: 0.96,
  sample_count: 4,
  frequency: 440,
  note: 'A4',
  midi_note: 69,
  target_frequency: 440,
  cents_error: -1.25,
} as const

const unstableResult = {
  ...stableResult,
  signal_state: 'unstable',
  stability: 0.3,
  sample_count: 1,
  frequency: 261.63,
  note: 'C4',
  midi_note: 60,
  cents_error: 8.5,
} as const

function mountPiano(): VueWrapper {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Piano, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: { template: '<a><slot /></a>' },
        ElButton: { template: '<button v-bind="$attrs"><slot /></button>' },
        PianoKeyboard: {
          props: ['activeMidi'],
          template: '<div data-test="keyboard">{{ activeMidi }}</div>',
        },
      },
    },
  })
}

async function start(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}

describe('Piano view lifecycle', () => {
  beforeEach(() => {
    harness.microphones.length = 0
    harness.sockets.length = 0
    harness.sampleRate = 44100
    harness.connectError = null
  })

  it('starts capture, connects with the actual sample rate, and forwards frames', async () => {
    const wrapper = mountPiano()

    await start(wrapper)
    const frame = new Float32Array([0.5, -0.25])
    harness.microphones[0].emitFrame(frame)

    expect(harness.sockets[0].url).toBe('ws://localhost:8000/ws/piano?sample_rate=44100')
    expect(harness.sockets[0].sendAudio).toHaveBeenCalledWith(frame)
    expect(wrapper.text()).toContain('停止识别')
  })

  it('shows every stable value and uses only stable results for the main note and keyboard', async () => {
    const wrapper = mountPiano()
    const store = usePianoStore()
    await start(wrapper)

    harness.sockets[0].emitMessage(stableResult)
    await flushPromises()

    expect(wrapper.text()).toContain('A4')
    expect(wrapper.text()).toContain('MIDI 69')
    expect(wrapper.text()).toContain('440.0 Hz')
    expect(wrapper.text()).toContain('-1.3 cents')
    expect(wrapper.get('[data-test="keyboard"]').text()).toBe('69')

    harness.sockets[0].emitMessage(unstableResult)
    await flushPromises()

    expect(store.signalState).toBe('unstable')
    expect(store.stability).toBe(0.3)
    expect(store.note).toBe('A4')
    expect(store.midiNote).toBe(69)
    expect(wrapper.get('[data-test="keyboard"]').text()).toBe('69')
  })

  it('preserves or clears the last stable result according to debounced silence', async () => {
    const wrapper = mountPiano()
    const store = usePianoStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableResult)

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
    expect(store.midiNote).toBeUndefined()
  })

  it('shows a backend error and releases microphone and socket resources', async () => {
    const wrapper = mountPiano()
    await start(wrapper)

    harness.sockets[0].emitMessage({ error: '输入格式无效，请重新启动识别' })
    await flushPromises()

    expect(wrapper.text()).toContain('输入格式无效，请重新启动识别')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('开始识别')
  })

  it('shows an actionable connection error and releases resources', async () => {
    const wrapper = mountPiano()
    await start(wrapper)

    harness.sockets[0].emitError()
    await flushPromises()

    expect(wrapper.text()).toContain('钢琴识别连接异常，请检查后端服务后重试')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('开始识别')
  })

  it('cleans up an unexpected remote close and keeps an actionable message', async () => {
    const wrapper = mountPiano()
    await start(wrapper)

    harness.sockets[0].emitRemoteClose()
    await flushPromises()

    expect(wrapper.text()).toContain('钢琴识别连接已意外断开，请重新开始识别')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain('开始识别')
  })

  it('handles initial connection rejection with cleanup and a visible error', async () => {
    harness.connectError = new Error('钢琴识别服务连接失败')
    const wrapper = mountPiano()

    await start(wrapper)

    expect(wrapper.text()).toContain('钢琴识别服务连接失败')
    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })

  it('user stop resets displayed state and releases resources', async () => {
    const wrapper = mountPiano()
    const store = usePianoStore()
    await start(wrapper)
    harness.sockets[0].emitMessage(stableResult)

    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(store.isReady).toBe(false)
    expect(wrapper.text()).toContain('开始识别')
  })

  it('releases resources when unmounted', async () => {
    const wrapper = mountPiano()
    await start(wrapper)

    wrapper.unmount()
    await flushPromises()

    expect(harness.sockets[0].close).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })
})
