import { describe, expect, it } from 'vitest'

import { buildBackendWebSocketUrl } from './backend'

describe('buildBackendWebSocketUrl', () => {
  it('uses the existing localhost backend when no override is configured', () => {
    expect(buildBackendWebSocketUrl('/ws/piano?sample_rate=48000', undefined)).toBe(
      'ws://localhost:8000/ws/piano?sample_rate=48000',
    )
  })

  it('uses an explicit WebSocket origin without changing the product path', () => {
    expect(buildBackendWebSocketUrl('/ws/piano?sample_rate=48000', 'ws://127.0.0.1:18000')).toBe(
      'ws://127.0.0.1:18000/ws/piano?sample_rate=48000',
    )
    expect(buildBackendWebSocketUrl('/ws/tuner?sample_rate=44100', 'wss://audio.example.test')).toBe(
      'wss://audio.example.test/ws/tuner?sample_rate=44100',
    )
  })

  it.each([
    ['relative backend origin', '/backend'],
    ['HTTP backend origin', 'http://localhost:18000'],
    ['blank backend origin', '   '],
    ['origin containing a path', 'ws://localhost:18000/backend'],
    ['path without a leading slash', 'ws/piano'],
  ])('rejects %s', (_description, value) => {
    if (value.startsWith('ws/')) {
      expect(() => buildBackendWebSocketUrl(value, 'ws://localhost:18000')).toThrow(
        'WebSocket path must start with /',
      )
      return
    }
    expect(() => buildBackendWebSocketUrl('/ws/piano', value)).toThrow(
      'VITE_BACKEND_WS_ORIGIN',
    )
  })
})
