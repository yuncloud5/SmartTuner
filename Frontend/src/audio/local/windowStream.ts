/** 以采样点计步，避免浏览器分帧大小影响分析窗口。 */
export class WindowStream {
  private readonly buffer: Float32Array
  private position = 0
  private filled = 0
  private sinceAnalysis = 0

  constructor(private readonly size: number, private readonly hop: number) {
    this.buffer = new Float32Array(size)
  }

  push<T>(frame: Float32Array, analyze: (window: Float32Array) => T): T[] {
    const results: T[] = []
    for (const sample of frame) {
      this.buffer[this.position] = sample
      this.position = (this.position + 1) % this.size
      this.filled = Math.min(this.filled + 1, this.size)
      this.sinceAnalysis++
      if (this.filled < this.size || this.sinceAnalysis < this.hop) continue
      this.sinceAnalysis = 0
      const ordered = new Float32Array(this.size)
      const tail = this.buffer.subarray(this.position)
      ordered.set(tail)
      ordered.set(this.buffer.subarray(0, this.position), tail.length)
      results.push(analyze(ordered))
    }
    return results
  }
}
