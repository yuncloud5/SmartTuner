import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { guitarHarness as harness, resetGuitarHarness } from '@/test/guitarTestHarness'
vi.mock('@/audio/microphone', async () => ({ MicrophoneCapture: (await import('@/test/guitarTestHarness')).MockMicrophone }))
vi.mock('@/audio/local/localGuitarAnalyzer', async () => ({ LocalGuitarAnalyzer: (await import('@/test/guitarTestHarness')).MockAnalyzer }))

import Tuner from './Tuner.vue'
import { useTunerStore } from '@/stores/tuner'
import type { TuningResult } from '@/types/tuner'

const stable: TuningResult = {
  silence: false, signal_state: 'stable', stability: 1, sample_count: 3,
  frequency: 82.41, note: 'E2', midi_note: 40, target_note: 'E2',
  target_frequency: 82.41, cents_error: 0, status: 'in_tune', string_index: 6,
}
function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Tuner, { global: { plugins: [pinia], stubs: {
    RouterLink: { template: '<a><slot /></a>' },
    ElButton: { template: '<button><slot /></button>' },
    ElAlert: { template: '<div><slot /></div>' },
    NoteDisplay: true, PitchMeter: true,
  } } })
}
async function start(wrapper: ReturnType<typeof mountView>) {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}
describe('吉他本地调音页面', () => {
  beforeEach(() => { resetGuitarHarness(); localStorage.clear() })
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })
  it('用预设启动 Worker 并传入实际采样率，无 WebSocket', async () => {
    const socket = vi.fn()
    vi.stubGlobal('WebSocket', socket)
    const wrapper = mountView()
    await start(wrapper)
    expect(harness.analyzers[0]).toMatchObject({
      mode: 'tuner', rate: 48000, notes: ['E4', 'B3', 'G3', 'D3', 'A2', 'E2'],
    })
    const frame = new Float32Array([0.2])
    harness.microphones[0].emitFrame(frame)
    expect(harness.analyzers[0].push).toHaveBeenCalledWith(frame)
    expect(socket).not.toHaveBeenCalled()
    wrapper.unmount()
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
  })
  it('保留短静音读数，持续静音清屏，停止释放资源', async () => {
    const wrapper = mountView()
    await start(wrapper)
    const store = useTunerStore()
    harness.analyzers[0].emitMessage(stable)
    harness.analyzers[0].emitMessage({ ...stable, signal_state: 'unstable' })
    expect(store.note).toBe('E2')
    harness.analyzers[0].emitMessage({ silence: true, signal_state: 'silence', clear_display: false })
    expect(store.isReady).toBe(true)
    harness.analyzers[0].emitMessage({ silence: true, signal_state: 'silence', clear_display: true })
    expect(store.isReady).toBe(false)
    await wrapper.get('button').trigger('click')
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('传入 Drop D 目标并忽略停止后的旧结果', async () => {
    const wrapper = mountView()
    await wrapper.get('.preset-selector select').setValue('drop_d')
    await start(wrapper)
    expect(harness.analyzers[0].notes).toEqual(['E4', 'B3', 'G3', 'D3', 'A2', 'D2'])
    await wrapper.get('button').trigger('click')
    await start(wrapper)
    harness.analyzers[0].emitMessage(stable)
    expect(useTunerStore().isReady).toBe(false)
    wrapper.unmount()
  })
  it('授权失败及 Worker 失败都释放采集', async () => {
    harness.microphoneStart = 'reject'
    const wrapper = mountView()
    await start(wrapper)
    expect(wrapper.text()).toContain('麦克风权限被拒绝')
    harness.microphoneStart = 'resolve'
    await start(wrapper)
    harness.analyzers[0].emitError()
    await flushPromises()
    expect(wrapper.text()).toContain('本地吉他识别失败')
    expect(harness.microphones[1].stop).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('离开页面时释放迟到的授权', async () => {
    harness.microphoneStart = 'pending'
    const wrapper = mountView()
    await wrapper.get('button').trigger('click')
    wrapper.unmount()
    harness.pendingStarts[0](48000)
    await flushPromises()
    expect(harness.analyzers).toHaveLength(0)
    expect(harness.microphones[0].stop).toHaveBeenCalledTimes(2)
  })
})