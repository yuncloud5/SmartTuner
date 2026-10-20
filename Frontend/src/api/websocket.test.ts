import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TunerWebSocket } from './websocket'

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
    if (this.readyState === FakeWebSocket.CLOSED) return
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

  disconnect(): void {
    this.readyState = FakeWebSocket.CLOSED
    this.onclose?.(new CloseEvent('close'))
  }

  receive(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }))
  }
}

describe('TunerWebSocket', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    vi.useFakeTimers()
    vi.stubGlobal('WebSocket', FakeWebSocket)
    vi.spyOn(console, 'log').mockImplementation(() => undefined)
    vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('connects, parses valid JSON, and forwards messages', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const onMessage = vi.fn()
    client.onMessage(onMessage)

    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected
    socket.receive(JSON.stringify({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    }))

    expect(socket.url).toBe('ws://example.test/tuner')
    expect(onMessage).toHaveBeenCalledWith({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    })
    client.close()
  })

  it('encodes each audio sample as float32 little-endian bytes', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected

    client.sendAudio(new Float32Array([1.25, -2.5]))

    const sent = socket.send.mock.calls[0][0] as ArrayBuffer
    const view = new DataView(sent)
    expect(sent.byteLength).toBe(2 * Float32Array.BYTES_PER_ELEMENT)
    expect(view.getFloat32(0, true)).toBe(1.25)
    expect(view.getFloat32(4, true)).toBe(-2.5)
    client.close()
  })

  it('reports a schema error instead of forwarding malformed JSON', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const onMessage = vi.fn()
    const onError = vi.fn()
    client.onMessage(onMessage)
    client.onError(onError)

    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected
    socket.receive(JSON.stringify({ silence: false, signal_state: 'stable' }))

    expect(onMessage).not.toHaveBeenCalled()
    expect(onError).toHaveBeenCalledWith(expect.any(Error))
    expect((onError.mock.calls[0][0] as Error).message).toContain('响应格式')
    client.close()
  })

  it('reconnects after an unexpected close', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const connected = client.connect()
    const firstSocket = FakeWebSocket.instances[0]
    firstSocket.open()
    await connected

    firstSocket.disconnect()
    await vi.advanceTimersByTimeAsync(1000)

    expect(FakeWebSocket.instances).toHaveLength(2)
    FakeWebSocket.instances[1].open()
    client.close()
  })

  it('does not reconnect after the user closes while a retry is pending', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected

    socket.disconnect()
    expect(vi.getTimerCount()).toBe(1)

    client.close()
    await vi.advanceTimersByTimeAsync(1000)

    expect(FakeWebSocket.instances).toHaveLength(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('shares one pending connection instead of creating a second socket', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')

    const firstConnection = client.connect()
    const duplicateConnection = client.connect()

    expect(duplicateConnection).toBe(firstConnection)
    expect(FakeWebSocket.instances).toHaveLength(1)

    FakeWebSocket.instances[0].open()
    await firstConnection
    client.close()
  })

  it('ignores late close events from a socket replaced by a new connection', async () => {
    const client = new TunerWebSocket('ws://example.test/tuner')
    const firstConnection = client.connect()
    const firstSocket = FakeWebSocket.instances[0]
    firstSocket.open()
    await firstConnection
    client.close()

    const secondConnection = client.connect()
    const secondSocket = FakeWebSocket.instances[1]

    firstSocket.disconnect()
    await vi.advanceTimersByTimeAsync(1000)

    expect(FakeWebSocket.instances).toHaveLength(2)

    secondSocket.open()
    await secondConnection
    client.close()
  })
})
