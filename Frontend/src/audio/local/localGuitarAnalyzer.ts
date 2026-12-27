import type { GuitarMode, GuitarResponse, GuitarResults } from './guitarAnalysis.worker'

/** 将采样帧交给 Worker，限制积压并在停止时释放线程。 */
export class LocalGuitarAnalyzer<M extends GuitarMode> {
  private readonly worker: Worker
  private pending: Float32Array[] = []
  private busy = false
  private closed = false
  private reset = false

  constructor(
    mode: M, sampleRate: number, notes: readonly string[],
    private readonly onResult: (result: GuitarResults[M]) => void,
    private readonly onError: (message: string) => void,
  ) {
    this.worker = new Worker(new URL('./guitarAnalysis.worker.ts', import.meta.url), { type: 'module' })
    this.worker.onmessage = ({ data }: MessageEvent<GuitarResponse>) => {
      if (this.closed) return
      if (data.type === 'error') { this.onError(data.message); return }
      for (const result of data.results) {
        if (this.closed) return
        // Worker 初始化时固定了模式，返回值与该模式对应。
        this.onResult(result as GuitarResults[M])
      }
      this.busy = false
      this.flush()
    }
    this.worker.onerror = () => { if (!this.closed) this.onError('本地吉他识别失败，请重新开始') }
    this.worker.postMessage({ type: 'init', mode, sampleRate, notes: [...notes] })
  }

  push(frame: Float32Array): void {
    if (this.closed || !frame.length) return
    if (this.pending.length >= 8) { this.pending = []; this.reset = true }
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
