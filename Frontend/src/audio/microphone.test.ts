import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MicrophoneCapture } from './microphone'

type AudioWorkletMessageHandler = ((event: MessageEvent) => void) | null

interface AudioHarness {
  context: {
    sampleRate: number
    destination: AudioDestinationNode
    resume: ReturnType<typeof vi.fn>
    close: ReturnType<typeof vi.fn>
    audioWorklet: { addModule: ReturnType<typeof vi.fn> }
    createMediaStreamSource: ReturnType<typeof vi.fn>
    createGain: ReturnType<typeof vi.fn>
  }
  source: { connect: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn> }
  processor: {
    connect: ReturnType<typeof vi.fn>
    disconnect: ReturnType<typeof vi.fn>
    port: { onmessage: AudioWorkletMessageHandler }
  }
  gain: {
    connect: ReturnType<typeof vi.fn>
    disconnect: ReturnType<typeof vi.fn>
    gain: { value: number }
  }
  stream: { getTracks: ReturnType<typeof vi.fn> }
  tracks: Array<{ stop: ReturnType<typeof vi.fn> }>
  getUserMedia: ReturnType<typeof vi.fn>
}

function installAudioHarness(): AudioHarness {
  const tracks = [{ stop: vi.fn() }, { stop: vi.fn() }]
  const stream = { getTracks: vi.fn(() => tracks) }
  const source = { connect: vi.fn(), disconnect: vi.fn() }
  const processor = {
    connect: vi.fn(),
    disconnect: vi.fn(),
    port: { onmessage: null as AudioWorkletMessageHandler },
  }
  const gain = { connect: vi.fn(), disconnect: vi.fn(), gain: { value: 1 } }
  const audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) }
  const context = {
    sampleRate: 48000,
    destination: {} as AudioDestinationNode,
    resume: vi.fn().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    audioWorklet,
    createMediaStreamSource: vi.fn(() => source),
    createGain: vi.fn(() => gain),
  }
  const getUserMedia = vi.fn().mockResolvedValue(stream)

  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia },
  })
  // Vitest 4 models constructor mocks like JavaScript itself: an arrow cannot
  // be called with `new`. A named function keeps the production constructor
  // boundary under test instead of replacing MicrophoneCapture's behavior.
  vi.stubGlobal('AudioContext', vi.fn(function AudioContextMock() {
    return context
  }))
  vi.stubGlobal('AudioWorkletNode', vi.fn(function AudioWorkletNodeMock() {
    return processor
  }))

  return { context, source, processor, gain, stream, tracks, getUserMedia }
}

describe('MicrophoneCapture', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reports unsupported microphone capture explicitly', async () => {
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: undefined,
    })

    await expect(new MicrophoneCapture().start(vi.fn())).rejects.toThrow(
      '当前浏览器不支持麦克风采集',
    )
  })

  it('leaves no active resources when permission or device access is rejected', async () => {
    const getUserMedia = vi.fn().mockRejectedValue(new Error('Permission denied'))
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    })
    const audioContext = vi.fn()
    vi.stubGlobal('AudioContext', audioContext)
    const capture = new MicrophoneCapture()

    await expect(capture.start(vi.fn())).rejects.toThrow('Permission denied')

    expect(audioContext).not.toHaveBeenCalled()
    expect(capture.isRunning).toBe(false)
    expect(capture.sampleRate).toBeNull()
  })

  it('starts mono capture, resumes audio, reports its real rate, and copies frames', async () => {
    const harness = installAudioHarness()
    const onFrame = vi.fn()
    const capture = new MicrophoneCapture()

    await expect(capture.start(onFrame, 1024)).resolves.toBe(48000)

    expect(harness.getUserMedia).toHaveBeenCalledWith({
      audio: {
        channelCount: 1,
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
      },
    })
    expect(harness.context.resume).toHaveBeenCalledOnce()
    expect(harness.context.audioWorklet.addModule).toHaveBeenCalledOnce()
    expect(harness.context.audioWorklet.addModule.mock.calls[0][0]).toContain(
      '/audio/microphone-processor.js',
    )
    expect(harness.source.connect).toHaveBeenCalledWith(harness.processor)
    expect(harness.processor.connect).toHaveBeenCalledWith(harness.gain)
    expect(harness.gain.connect).toHaveBeenCalledWith(harness.context.destination)
    expect(harness.gain.gain.value).toBe(0)

    const browserFrame = new Float32Array([0.25, -0.5])
    harness.processor.port.onmessage?.({ data: browserFrame } as MessageEvent)
    const copiedFrame = onFrame.mock.calls[0][0] as Float32Array
    browserFrame[0] = 1

    expect(copiedFrame).toEqual(new Float32Array([0.25, -0.5]))
    expect(copiedFrame).not.toBe(browserFrame)
  })

  it('stops every resource, clears handlers, and remains safe when repeated', async () => {
    const harness = installAudioHarness()
    const capture = new MicrophoneCapture()
    await capture.start(vi.fn())

    await capture.stop()
    await capture.stop()

    expect(harness.processor.port.onmessage).toBeNull()
    expect(harness.processor.disconnect).toHaveBeenCalledOnce()
    expect(harness.source.disconnect).toHaveBeenCalledOnce()
    expect(harness.gain.disconnect).toHaveBeenCalledOnce()
    expect(harness.tracks[0].stop).toHaveBeenCalledOnce()
    expect(harness.tracks[1].stop).toHaveBeenCalledOnce()
    expect(harness.context.close).toHaveBeenCalledOnce()
    expect(capture.isRunning).toBe(false)
    expect(capture.sampleRate).toBeNull()
  })

  it('cleans acquired resources when startup fails part way through', async () => {
    const harness = installAudioHarness()
    harness.context.audioWorklet.addModule.mockRejectedValue(new Error('worklet unavailable'))
    const capture = new MicrophoneCapture()

    await expect(capture.start(vi.fn())).rejects.toThrow('worklet unavailable')

    expect(harness.source.disconnect).not.toHaveBeenCalled()
    expect(harness.tracks[0].stop).toHaveBeenCalledOnce()
    expect(harness.tracks[1].stop).toHaveBeenCalledOnce()
    expect(harness.context.close).toHaveBeenCalledOnce()
    expect(capture.isRunning).toBe(false)
    expect(capture.sampleRate).toBeNull()
  })
})
