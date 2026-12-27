import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { guitarHarness as harness, resetGuitarHarness } from '@/test/guitarTestHarness'
vi.mock('@/audio/microphone', async () => ({ MicrophoneCapture: (await import('@/test/guitarTestHarness')).MockMicrophone }))
vi.mock('@/audio/local/localGuitarAnalyzer', async () => ({ LocalGuitarAnalyzer: (await import('@/test/guitarTestHarness')).MockAnalyzer }))

import Chord from './Chord.vue'
import { useChordStore } from '@/stores/chord'
import type { ChordAnalysisResponse } from '@/types/chord'

const stable: ChordAnalysisResponse = {
  recognized: true, silence: false, signal_state: 'stable', stability: 1, sample_count: 3,
  clear_display: false, label: 'C_major', root: 'C', quality: 'major', confidence: 0.82,
  similarity: 0.9, margin: 0.2, chord_tone_ratio: 0.91, candidates: [
    { label: 'C_major', root: 'C', quality: 'major', similarity: 0.9, chord_tone_ratio: 0.91 },
  ], rejection_reason: '', analysis_window_size: 12288, analysis_time_ms: 2,
}
function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(Chord, { global: { plugins: [pinia], stubs: {
    RouterLink: { template: '<a><slot /></a>' },
    ElButton: { template: '<button><slot /></button>' },
  } } })
}
async function start(wrapper: ReturnType<typeof mountView>) {
  await wrapper.get('button').trigger('click')
  await flushPromises()
}
describe('本地和弦页面', () => {
  beforeEach(resetGuitarHarness)
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })
  it('本地采集和分析，不连接 WebSocket', async () => {
    const socket = vi.fn()
    vi.stubGlobal('WebSocket', socket)
    const wrapper = mountView()
    await start(wrapper)
    expect(harness.analyzers[0]).toMatchObject({ mode: 'chord', rate: 48000 })
    const frame = new Float32Array([0.1])
    harness.microphones[0].emitFrame(frame)
    expect(harness.analyzers[0].push).toHaveBeenCalledWith(frame)
    expect(socket).not.toHaveBeenCalled()
    wrapper.unmount()
    expect(harness.analyzers[0].stop).toHaveBeenCalledOnce()
  })
  it('只显示稳定结果并在持续拒识后清屏', async () => {
    const wrapper = mountView()
    await start(wrapper)
    const store = useChordStore()
    harness.analyzers[0].emitMessage(stable)
    const rejected: ChordAnalysisResponse = {
      ...stable, recognized: false, signal_state: 'unstable', label: null, root: null,
      quality: null, rejection_reason: 'ambiguous', candidates: [],
    }
    harness.analyzers[0].emitMessage(rejected)
    expect(store.label).toBe('C_major')
    harness.analyzers[0].emitMessage({ ...rejected, clear_display: true })
    expect(store.label).toBe('')
    await wrapper.get('button').trigger('click')
    expect(harness.microphones[0].stop).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('分析失败后可重试并忽略旧结果', async () => {
    const wrapper = mountView()
    await start(wrapper)
    harness.analyzers[0].emitError()
    await flushPromises()
    expect(wrapper.text()).toContain('本地吉他识别失败')
    await start(wrapper)
    harness.analyzers[0].emitMessage(stable)
    expect(useChordStore().label).toBe('')
    harness.analyzers[1].emitMessage(stable)
    expect(useChordStore().label).toBe('C_major')
    wrapper.unmount()
  })
  it('拒绝麦克风权限时显示错误', async () => {
    harness.microphoneStart = 'reject'
    const wrapper = mountView()
    await start(wrapper)
    expect(wrapper.text()).toContain('麦克风权限被拒绝')
    expect(harness.analyzers).toHaveLength(0)
    wrapper.unmount()
  })
})