import { vi } from 'vitest'
import type { GuitarMode, GuitarResults } from '@/audio/local/guitarAnalysis.worker'

export const guitarHarness = {
  microphones: [] as MockMicrophone[],
  analyzers: [] as MockAnalyzer[],
  microphoneStart: 'resolve' as 'resolve' | 'pending' | 'reject',
  pendingStarts: [] as ((rate: number) => void)[],
  sampleRate: 48000,
}

export function resetGuitarHarness(): void {
  guitarHarness.microphones.length = 0
  guitarHarness.analyzers.length = 0
  guitarHarness.pendingStarts.length = 0
  guitarHarness.microphoneStart = 'resolve'
  guitarHarness.sampleRate = 48000
}

export class MockMicrophone {
  private frame: ((frame: Float32Array) => void) | null = null
  start = vi.fn((callback: (frame: Float32Array) => void) => {
    this.frame = callback
    if (guitarHarness.microphoneStart === 'reject') return Promise.reject(new Error('麦克风权限被拒绝'))
    if (guitarHarness.microphoneStart === 'pending') {
      return new Promise<number>(resolve => guitarHarness.pendingStarts.push(resolve))
    }
    return Promise.resolve(guitarHarness.sampleRate)
  })
  stop = vi.fn(async () => {})
  emitFrame(frame: Float32Array): void { this.frame?.(frame) }
  constructor() { guitarHarness.microphones.push(this) }
}

export class MockAnalyzer {
  push = vi.fn()
  stop = vi.fn()
  constructor(
    readonly mode: GuitarMode, readonly rate: number, readonly notes: readonly string[],
    private readonly result: (value: GuitarResults[GuitarMode]) => void,
    private readonly error: (message: string) => void,
  ) { guitarHarness.analyzers.push(this) }
  emitMessage(value: GuitarResults[GuitarMode]): void { this.result(value) }
  emitError(): void { this.error('本地吉他识别失败') }
}
