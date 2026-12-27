import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocalGuitarAnalyzer } from './localGuitarAnalyzer'

class FakeWorker {
  static instances: FakeWorker[] = []
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  postMessage = vi.fn()
  terminate = vi.fn()
  constructor() { FakeWorker.instances.push(this) }
  acknowledge(): void {
    this.onmessage?.({ data: { type: 'results', results: [] } } as MessageEvent)
  }
}

afterEach(() => { FakeWorker.instances = []; vi.unstubAllGlobals() })

describe('吉他 Worker 生命周期', () => {
  it('传入目标、限制积压并在丢帧后重置窗口', () => {
    vi.stubGlobal('Worker', FakeWorker)
    const analyzer = new LocalGuitarAnalyzer('tuner', 48000, ['E2'], vi.fn(), vi.fn())
    const worker = FakeWorker.instances[0]
    expect(worker.postMessage).toHaveBeenCalledWith({ type: 'init', mode: 'tuner', sampleRate: 48000, notes: ['E2'] })
    for (let i = 0; i < 11; i++) analyzer.push(new Float32Array([i]))
    expect(worker.postMessage).toHaveBeenCalledTimes(2)
    worker.acknowledge()
    expect(worker.postMessage.mock.calls[2][0]).toMatchObject({ type: 'frame', reset: true })
    analyzer.stop()
    analyzer.push(new Float32Array([1]))
    expect(worker.terminate).toHaveBeenCalledOnce()
    expect(worker.postMessage).toHaveBeenCalledTimes(3)
  })

  it('将 Worker 错误交给会话并在停止后移除回调', () => {
    vi.stubGlobal('Worker', FakeWorker)
    const onError = vi.fn()
    const analyzer = new LocalGuitarAnalyzer('chord', 44100, [], vi.fn(), onError)
    const worker = FakeWorker.instances[0]
    worker.onerror?.()
    expect(onError).toHaveBeenCalledOnce()
    analyzer.stop()
    expect(worker.onmessage).toBeNull()
    expect(worker.onerror).toBeNull()
  })
})
