import { describe, expect, it } from 'vitest'
import { encodeFloat32LittleEndian } from './pcm'

describe('WebSocket PCM encoder', () => {
  it('encodes the exact Float32 view as little-endian bytes', () => {
    const backing = new Float32Array([99, 1.25, -2.5, 77])
    const encoded = encodeFloat32LittleEndian(backing.subarray(1, 3))
    const view = new DataView(encoded)

    expect(encoded.byteLength).toBe(2 * Float32Array.BYTES_PER_ELEMENT)
    expect(view.getFloat32(0, true)).toBe(1.25)
    expect(view.getFloat32(4, true)).toBe(-2.5)
  })
})
