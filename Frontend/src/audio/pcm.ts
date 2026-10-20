/** Encode a Float32 view as the WebSocket protocol's little-endian PCM. */
export function encodeFloat32LittleEndian(audio: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(audio.byteLength)
  const view = new DataView(buffer)

  for (let index = 0; index < audio.length; index += 1) {
    view.setFloat32(index * Float32Array.BYTES_PER_ELEMENT, audio[index], true)
  }

  return buffer
}
