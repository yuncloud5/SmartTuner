import { PianoStreamAnalyzer, type PianoObservation } from './pianoStream'

type Request =
  | { type: 'init'; sampleRate: number }
  | { type: 'frame'; frame: Float32Array; reset: boolean }

export type PianoWorkerResponse =
  | { type: 'results'; results: PianoObservation[] }
  | { type: 'error'; message: string }

// 避免把 Web Worker 的全局类型混入 Vue 的 DOM 类型声明。
const worker = self as unknown as {
  onmessage: (event: MessageEvent<Request>) => void
  postMessage: (message: PianoWorkerResponse) => void
}
let analyzer: PianoStreamAnalyzer | null = null
let sampleRate = 0
worker.onmessage = ({ data }) => {
  try {
    if (data.type === 'init') {
      sampleRate = data.sampleRate
      analyzer = new PianoStreamAnalyzer(sampleRate)
      return
    }
    if (!analyzer) throw new Error('本地识别器尚未初始化')
    // 队列溢出会造成采样不连续，重置窗口以免拼接不相邻的声音。
    if (data.reset) analyzer = new PianoStreamAnalyzer(sampleRate)
    worker.postMessage({ type: 'results', results: analyzer.push(data.frame) })
  } catch (error) {
    worker.postMessage({ type: 'error', message: error instanceof Error ? error.message : '本地音频分析失败' })
  }
}
