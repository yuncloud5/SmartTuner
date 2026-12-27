export type AudioFrameHandler = (audio: Float32Array) => void

const microphoneProcessorUrl = new URL(
  `${import.meta.env.BASE_URL}audio/microphone-processor.js`,
  window.location.origin,
)

/**
 * 浏览器麦克风采集器。
 *
 * 将麦克风输入转为单声道 Float32 PCM 帧。
 * 调用方决定将帧交给本地分析器还是 WebSocket 客户端。
 */
export class MicrophoneCapture {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private processor: AudioWorkletNode | null = null
  private silentGain: GainNode | null = null

  get sampleRate(): number | null {
    return this.context?.sampleRate ?? null
  }

  get isRunning(): boolean {
    return this.stream !== null
  }

  async start(onFrame: AudioFrameHandler, bufferSize = 2048): Promise<number> {
    if (this.isRunning && this.sampleRate !== null) {
      return this.sampleRate
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前浏览器不支持麦克风采集')
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      })
      this.context = new AudioContext()
      await this.context.resume()

      if (!this.context.audioWorklet || typeof AudioWorkletNode === 'undefined') {
        throw new Error('当前浏览器不支持 AudioWorklet 麦克风采集')
      }

      await this.context.audioWorklet.addModule(microphoneProcessorUrl.href)
      this.source = this.context.createMediaStreamSource(this.stream)
      this.processor = new AudioWorkletNode(this.context, 'smarttuner-microphone-processor', {
        channelCount: 1,
        channelCountMode: 'explicit',
        channelInterpretation: 'speakers',
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
        processorOptions: { bufferSize },
      })
      this.silentGain = this.context.createGain()
      this.silentGain.gain.value = 0

      this.processor.port.onmessage = (event) => {
        const data = event.data
        const frame = data instanceof Float32Array
          ? data
          : data instanceof ArrayBuffer
            ? new Float32Array(data)
            : null
        if (!frame || frame.length === 0) {
          return
        }
        onFrame(new Float32Array(frame))
      }

      // AudioWorkletNode 仍需连接到输出端才能持续处理；经零增益节点连接，
      // 避免将麦克风声音回放到扬声器。
      this.source.connect(this.processor)
      this.processor.connect(this.silentGain)
      this.silentGain.connect(this.context.destination)

      return this.context.sampleRate
    } catch (error) {
      await this.stop()
      throw error
    }
  }

  async stop(): Promise<void> {
    if (this.processor) {
      this.processor.port.onmessage = null
      this.processor.disconnect()
      this.processor = null
    }
    if (this.source) {
      this.source.disconnect()
      this.source = null
    }
    if (this.silentGain) {
      this.silentGain.disconnect()
      this.silentGain = null
    }
    if (this.stream) {
      this.stream.getTracks().forEach((track) => track.stop())
      this.stream = null
    }
    if (this.context) {
      await this.context.close()
      this.context = null
    }
  }
}
