import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PianoWebSocket } from './piano_websocket'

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

  disconnect(): void {
    this.readyState = FakeWebSocket.CLOSED
    this.onclose?.(new CloseEvent('close'))
  }

  receive(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }))
  }
}

describe('PianoWebSocket', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    vi.stubGlobal('WebSocket', FakeWebSocket)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('connects, parses valid JSON, and forwards messages', async () => {
    const client = new PianoWebSocket('ws://example.test/piano')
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

    expect(socket.url).toBe('ws://example.test/piano')
    expect(onMessage).toHaveBeenCalledWith({
      silence: true,
      signal_state: 'silence',
      clear_display: false,
    })
  })

  it('exposes connection and malformed-message errors to an error callback', async () => {
    const connectionClient = new PianoWebSocket('ws://example.test/piano')
    const onConnectionError = vi.fn()
    connectionClient.onError(onConnectionError)
    const connected = connectionClient.connect()
    const connectionSocket = FakeWebSocket.instances[0]
    const event = connectionSocket.fail()

    await expect(connected).rejects.toThrow('钢琴识别服务连接失败')
    expect(onConnectionError).toHaveBeenCalledWith(event)

    const messageClient = new PianoWebSocket('ws://example.test/piano')
    const onMessageError = vi.fn()
    messageClient.onError(onMessageError)
    const secondConnection = messageClient.connect()
    const messageSocket = FakeWebSocket.instances[1]
    messageSocket.open()
    await secondConnection

    expect(() => messageSocket.receive('{not json')).not.toThrow()
    expect(onMessageError).toHaveBeenCalledWith(expect.any(Error))
    expect((onMessageError.mock.calls[0][0] as Error).message).toContain('响应格式')
  })

  it('rejects JSON that is missing required note fields', async () => {
    const client = new PianoWebSocket('ws://example.test/piano')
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
  })

  it('ignores late messages and errors from a replaced socket', async () => {
    const client = new PianoWebSocket('ws://example.test/piano')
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

    firstSocket.receive(JSON.stringify({ silence: true, signal_state: 'silence', clear_display: false }))
    firstSocket.fail()

    expect(onMessage).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
    client.close()
  })

  it('sends only the exact bytes represented by a Float32Array view', async () => {
    const client = new PianoWebSocket('ws://example.test/piano')
    const connected = client.connect()
    const socket = FakeWebSocket.instances[0]
    socket.open()
    await connected
    const backing = new Float32Array([99, 1.25, -2.5, 77])

    client.sendAudio(backing.subarray(1, 3))

    const sent = socket.send.mock.calls[0][0] as ArrayBuffer
    expect(sent.byteLength).toBe(2 * Float32Array.BYTES_PER_ELEMENT)
    const view = new DataView(sent)
    expect(view.getFloat32(0, true)).toBe(1.25)
    expect(view.getFloat32(4, true)).toBe(-2.5)
  })

  it('closes the underlying connection only once', async () => {
    const client = new PianoWebSocket('ws://example.test/piano')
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
})
