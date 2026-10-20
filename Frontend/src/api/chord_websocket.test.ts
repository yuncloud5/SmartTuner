import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChordWebSocket } from './chord_websocket'

class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static readonly CLOSED = 3

  readonly url: string
  readyState = FakeWebSocket.CONNECTING
  onopen: ((event: Event) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  send = vi.fn()
  close = vi.fn(() => {
    this.readyState = FakeWebSocket.CLOSED
    this.onclose?.(new CloseEvent('close'))
  })

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
  }

  open(): void {
    this.readyState = FakeWebSocket.OPEN
    this.onopen?.(new Event('open'))
  }

  fail(): Event {
    const event = new Event('error')
    this.onerror?.(event)
    return event
  }

  receive(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }))
  }
}

const stablePayload = {
  recognized: true,
  silence: false,
  signal_state: 'stable',
  stability: 1,
  sample_count: 3,
  clear_display: false,
  label: 'C_major',
  root: 'C',
  quality: 'major',
  confidence: 0.82,
  similarity: 0.9,
  margin: 0.2,
  chord_tone_ratio: 0.91,
  candidates: [{
    label: 'C_major',
    root: 'C',
    quality: 'major',
    similarity: 0.9,
    chord_tone_ratio: 0.91,
  }],
  rejection_reason: '',
  analysis_window_size: 4096,
  analysis_time_ms: 2.1,
}

describe('ChordWebSocket', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    vi.stubGlobal('WebSocket', FakeWebSocket)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('connects and forwards a runtime-validated stable response', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const onMessage = vi.fn()
    client.onMessage(onMessage)

    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected
    socket.receive(JSON.stringify(stablePayload))

    expect(socket.url).toBe('ws://example.test/ws/chord')
    expect(onMessage).toHaveBeenCalledWith(stablePayload)
  })

  it.each([
    { ...stablePayload, signal_state: 'settled' },
    { ...stablePayload, confidence: '0.82' },
    { ...stablePayload, sample_count: 2.5 },
    { ...stablePayload, recognized: false },
    { ...stablePayload, candidates: [] },
  ])('reports valid-JSON schema violations instead of forwarding them', async (payload) => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const onMessage = vi.fn()
    const onError = vi.fn()
    client.onMessage(onMessage)
    client.onError(onError)
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected

    socket.receive(JSON.stringify(payload))

    expect(onMessage).not.toHaveBeenCalled()
    expect(onError).toHaveBeenCalledWith(expect.any(Error))
    expect((onError.mock.calls[0][0] as Error).message).toContain('响应格式无效')
  })

  it('accepts a structured backend error for actionable page cleanup', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const onMessage = vi.fn()
    client.onMessage(onMessage)
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected

    socket.receive(JSON.stringify({ error: '采样率无效' }))

    expect(onMessage).toHaveBeenCalledWith({ error: '采样率无效' })
  })

  it('ignores late messages and errors from a replaced socket', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const onMessage = vi.fn()
    const onError = vi.fn()
    client.onMessage(onMessage)
    client.onError(onError)

    const firstConnection = client.connect()
    const firstSocket = FakeWebSocket.instances[0]
    firstSocket.open()
    await firstConnection
    client.close()

    const secondConnection = client.connect()
    const secondSocket = FakeWebSocket.instances[1]
    secondSocket.open()
    await secondConnection

    firstSocket.receive(JSON.stringify(stablePayload))
    firstSocket.fail()

    expect(onMessage).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
    client.close()
  })

  it('sends only the bytes represented by a Float32Array view', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected
    const backing = new Float32Array([99, 1.25, -2.5, 77])

    client.sendAudio(backing.subarray(1, 3))

    const sent = socket.send.mock.calls[0][0] as ArrayBuffer
    const view = new DataView(sent)
    expect(view.getFloat32(0, true)).toBe(1.25)
    expect(view.getFloat32(4, true)).toBe(-2.5)
  })

  it('closes the underlying socket only once', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const onClose = vi.fn()
    client.onClose(onClose)
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected

    client.close()
    client.close()

    expect(socket.close).toHaveBeenCalledOnce()
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('rejects a pending connection when closed before the socket opens', async () => {
    const client = new ChordWebSocket('ws://example.test/ws/chord')
    const connecting = client.connect()
    const socket = FakeWebSocket.instances[0]

    client.close()

    await expect(connecting).rejects.toThrow('建立前关闭')
    expect(socket.close).toHaveBeenCalledOnce()
  })
})
