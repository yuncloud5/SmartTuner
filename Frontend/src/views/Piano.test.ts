import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Piano from './Piano.vue'
import { usePianoStore } from '@/stores/piano'
import type { PianoObservation } from '@/audio/piano/pianoStream'

const harness = vi.hoisted(() => ({
  microphones: [] as Array<{ start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn>; frame: (data: Float32Array) => void }>,
  analyzers: [] as Array<{ push: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn>; result: (data: PianoObservation) => void; error: (message: string) => void }>,
  pending: null as ((rate: number) => void) | null,
  mode: 'resolve' as 'resolve' | 'pending' | 'reject',
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class {
    frame = (_data: Float32Array) => {}
    start = vi.fn((callback: (data: Float32Array) => void) => {
      this.frame = callback
      if (harness.mode === 'reject') return Promise.reject(new Error('麦克风权限被拒绝'))
      if (harness.mode === 'pending') return new Promise<number>(resolve => { harness.pending = resolve })
      return Promise.resolve(44100)
    })
    stop = vi.fn().mockResolvedValue(undefined)
    constructor() { harness.microphones.push(this) }
  },
}))

vi.mock('@/audio/piano/localAnalyzer', () => ({
  LocalPianoAnalyzer: class {
    push = vi.fn()
    stop = vi.fn()
    constructor(
      _rate: number,
      public result: (data: PianoObservation) => void,
      public error: (message: string) => void,
    ) { harness.analyzers.push(this) }
  },
}))

const stable: PianoObservation = {
  silence: false, signal_state: 'stable', stability: 0.96, sample_count: 4,
  frequency: 440, note: 'A4', midi_note: 69, target_frequency: 440, cents_error: 0,
}

function mountPiano(): VueWrapper {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Piano, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: { template: '<a><slot /></a>' },
        ElButton: { template: '<button><slot /></button>' },
        PianoKeyboard: { props: ['activeMidi'], template: '<div data-test="keyboard">{{ activeMidi }}</div>' },
      },
    },
  })
}

async function start(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  harness.microphones.length = 0
  harness.analyzers.length = 0
  harness.pending = null
  harness.mode = 'resolve'
})
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs() })

describe('钢琴本地识别页面', () => {
  it('不连接 WebSocket，采集帧交给本地分析器', async () => {
    const socket = vi.fn()
    vi.stubGlobal('WebSocket', socket)
    vi.stubEnv('VITE_BACKEND_WS_ORIGIN', 'invalid')
    const wrapper = mountPiano()
    await start(wrapper)
    const frame = new Float32Array([0.2, -0.1])
    harness.microphones[0].frame(frame)
    expect(harness.analyzers[0].push).toHaveBeenCalledWith(frame)
    expect(socket).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('停止识别')
    wrapper.unmount()
  })

  it('稳定结果更新琴键，短静音保留读数，持续静音清屏', async () => {
    const wrapper = mountPiano()
    const store = usePianoStore()
    await start(wrapper)
    harness.analyzers[0].result(stable)
    await flushPromises()
    expect(wrapper.text()).toContain('A4')
    expect(wrapper.get('[data-test="keyboard"]').text()).toBe('69')
    harness.analyzers[0].result({ silence: true, signal_state: 'silence', clear_display: false })
    expect(store.note).toBe('A4')
    harness.analyzers[0].result({ silence: true, signal_state: 'silence', clear_display: true })
    expect(store.isReady).toBe(false)
    wrapper.unmount()
  })

  it('停止和卸载释放资源，忽略旧会话回调', async () => {
    const wrapper = mountPiano()
    const store = usePianoStore()
    await start(wrapper)
    const old = harness.analyzers[0]
    await wrapper.get('button').trigger('click')
    expect(old.stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    await start(wrapper)
    old.result(stable)
    expect(store.isReady).toBe(false)
    wrapper.unmount()
    expect(harness.analyzers[1].stop).toHaveBeenCalledOnce()
  })

  it('权限请求在卸载后完成时再次释放麦克风', async () => {
    harness.mode = 'pending'
    const wrapper = mountPiano()
    await wrapper.get('button').trigger('click')
    wrapper.unmount()
    harness.pending?.(44100)
    await flushPromises()
    expect(harness.analyzers).toHaveLength(0)
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
  })

  it('显示权限错误并释放资源', async () => {
    harness.mode = 'reject'
    const wrapper = mountPiano()
    await start(wrapper)
    expect(wrapper.text()).toContain('麦克风权限被拒绝')
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    expect(harness.analyzers).toHaveLength(0)
    wrapper.unmount()
  })

  it('Worker 失败时停止采集并显示错误', async () => {
    const wrapper = mountPiano()
    await start(wrapper)
    harness.analyzers[0].error('本地识别失败')
    await flushPromises()
    expect(wrapper.text()).toContain('本地识别失败')
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
})
