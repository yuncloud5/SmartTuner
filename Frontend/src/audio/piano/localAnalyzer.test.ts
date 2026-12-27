import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocalPianoAnalyzer } from './localAnalyzer'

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

afterEach(() => {
  FakeWorker.instances = []
  vi.unstubAllGlobals()
})

describe('本地 Worker 管理', () => {
  it('只保留有界队列，积压时重置窗口，停止后终止 Worker', () => {
    vi.stubGlobal('Worker', FakeWorker)
    const analyzer = new LocalPianoAnalyzer(48000, vi.fn(), vi.fn())
    const worker = FakeWorker.instances[0]
    expect(worker.postMessage).toHaveBeenCalledWith({ type: 'init', sampleRate: 48000 })
    for (let i = 0; i < 11; i++) analyzer.push(new Float32Array([i]))
    expect(worker.postMessage).toHaveBeenCalledTimes(2)
    worker.acknowledge()
    expect(worker.postMessage.mock.calls[2][0]).toMatchObject({ type: 'frame', reset: true })
    analyzer.stop()
    analyzer.push(new Float32Array([1]))
    expect(worker.terminate).toHaveBeenCalledOnce()
    expect(worker.postMessage).toHaveBeenCalledTimes(3)
  })
})
