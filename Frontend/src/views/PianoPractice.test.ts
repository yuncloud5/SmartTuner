import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { PianoObservation } from '@/audio/piano/pianoStream'
import PianoPractice from './PianoPractice.vue'

const harness = vi.hoisted(() => ({
  result: null as ((result: PianoObservation) => void) | null,
  stop: vi.fn(),
  start: vi.fn(),
}))

vi.mock('@/composables/useLocalPiano', async () => {
  const { ref } = await import('vue')
  return {
    useLocalPiano: (callback: (result: PianoObservation) => void, onStop?: () => void) => {
      harness.result = callback
      const connected = ref(false)
      harness.start.mockImplementation(async () => { connected.value = true; return true })
      harness.stop.mockImplementation(async () => { connected.value = false; onStop?.() })
      return { connected, connecting: ref(false), error: ref(null), start: harness.start, stop: harness.stop }
    },
  }
})

function stable(midi: number): PianoObservation {
  return {
    silence: false, signal_state: 'stable', stability: 1, sample_count: 3,
    midi_note: midi, note: midi === 60 ? 'C4' : 'D4',
    frequency: 261.63, target_frequency: 261.63, cents_error: 0,
  }
}

function mountPractice() {
  return mount(PianoPractice, {
    global: { stubs: {
      RouterLink: { template: '<a><slot /></a>' },
      PianoKeyboard: { props: ['activeMidi', 'minMidi', 'maxMidi'], template: '<div data-test="target">{{ activeMidi }}</div>' },
      CameraPreview: { template: '<div data-test="camera" />' },
    } },
  })
}

beforeEach(() => { harness.result = null })

describe('钢琴练习页面', () => {
  it('直接展示目标、启动识别并随正确音符推进', async () => {
    const wrapper = mountPractice()
    expect(wrapper.text()).toContain('C4')
    expect(wrapper.get('[data-test="target"]').text()).toBe('60')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    harness.result?.(stable(60))
    await flushPromises()
    expect(wrapper.get('[data-test="target"]').text()).toBe('62')
    expect(wrapper.text()).toContain('1 / 5')
    expect(wrapper.text()).toContain('结束练习')
    wrapper.unmount()
  })

  it('完成后停止采集并显示结果', async () => {
    const wrapper = mountPractice()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    for (const midi of [60, 62, 64, 65, 67]) harness.result?.(stable(midi))
    await flushPromises()
    expect(harness.stop).toHaveBeenCalled()
    expect(wrapper.text()).toContain('本轮结果')
    expect(wrapper.text()).toContain('完成 5 / 5')
    wrapper.unmount()
  })
})
