export type AudioFrameHandler = (audio: Float32Array) => void

/**
 * 浏览器麦克风采集器。
 *
 * 将麦克风输入转为单声道 Float32 PCM 帧，供 WebSocket 实时发送。
 */
export class MicrophoneCapture {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private processor: ScriptProcessorNode | null = null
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

      this.source = this.context.createMediaStreamSource(this.stream)
      this.processor = this.context.createScriptProcessor(bufferSize, 1, 1)
      this.silentGain = this.context.createGain()
      this.silentGain.gain.value = 0

      this.processor.onaudioprocess = (event) => {
        const input = event.inputBuffer.getChannelData(0)
        onFrame(new Float32Array(input))
      }

      // ScriptProcessorNode 需连接到输出端才能在部分浏览器中持续触发回调；
      // 经零增益节点连接，避免将麦克风声音回放到扬声器。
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
      this.processor.onaudioprocess = null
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
