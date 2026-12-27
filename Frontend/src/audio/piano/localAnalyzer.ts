import type { PianoObservation } from './pianoStream'
import type { PianoWorkerResponse } from './pianoAnalysis.worker'

/** 管理后台计算和有界队列，避免分析阻塞 Vue 页面。 */
export class LocalPianoAnalyzer {
  private readonly worker: Worker
  private busy = false
  private closed = false
  private reset = false
  private pending: Float32Array[] = []

  constructor(
    sampleRate: number,
    private readonly onResult: (result: PianoObservation) => void,
    private readonly onError: (message: string) => void,
  ) {
    this.worker = new Worker(new URL('./pianoAnalysis.worker.ts', import.meta.url), { type: 'module' })
    this.worker.onmessage = ({ data }: MessageEvent<PianoWorkerResponse>) => {
      if (this.closed) return
      if (data.type === 'error') {
        this.onError(data.message)
        return
      }
      for (const result of data.results) {
        if (this.closed) return
        this.onResult(result)
      }
      this.busy = false
      this.flush()
    }
    this.worker.onerror = () => {
      if (!this.closed) this.onError('浏览器本地音频分析失败，请重新开始识别')
    }
    this.worker.postMessage({ type: 'init', sampleRate })
  }

  push(frame: Float32Array): void {
    if (this.closed || frame.length === 0) return
    if (this.pending.length >= 8) {
      this.pending = []
      this.reset = true
    }
    this.pending.push(frame.slice())
    this.flush()
  }

  private flush(): void {
    if (this.closed || this.busy) return
    const frame = this.pending.shift()
    if (!frame) return
    this.busy = true
    this.worker.postMessage({ type: 'frame', frame, reset: this.reset }, [frame.buffer])
    this.reset = false
  }

  stop(): void {
    this.closed = true
    this.pending = []
    this.worker.onmessage = null
    this.worker.onerror = null
    this.worker.terminate()
  }
}
