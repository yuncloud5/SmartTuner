class SmartTunerMicrophoneProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super()

    const requestedBufferSize = options?.processorOptions?.bufferSize
    this.bufferSize = Number.isInteger(requestedBufferSize) && requestedBufferSize > 0
      ? requestedBufferSize
      : 2048
    this.buffer = new Float32Array(this.bufferSize)
    this.offset = 0
  }

  process(inputs) {
    const input = inputs[0]?.[0]
    if (!input) {
      return true
    }

    let inputOffset = 0
    while (inputOffset < input.length) {
      const copyLength = Math.min(input.length - inputOffset, this.bufferSize - this.offset)
      this.buffer.set(input.subarray(inputOffset, inputOffset + copyLength), this.offset)
      inputOffset += copyLength
      this.offset += copyLength

      if (this.offset === this.bufferSize) {
        const frame = this.buffer
        this.port.postMessage(frame, [frame.buffer])
        this.buffer = new Float32Array(this.bufferSize)
        this.offset = 0
      }
    }

    return true
  }
}

registerProcessor('smarttuner-microphone-processor', SmartTunerMicrophoneProcessor)
