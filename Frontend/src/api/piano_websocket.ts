import { PianoWebSocketResponse } from '@/types/piano'

export class PianoWebSocket {
  private ws: WebSocket | null = null
  private readonly url: string
  private messageCallback: ((data: PianoWebSocketResponse) => void) | null = null
  private closeCallback: (() => void) | null = null

  constructor(url: string) {
    this.url = url
  }

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.url)
      this.ws.onopen = () => resolve()
      this.ws.onerror = () => reject(new Error('钢琴识别服务连接失败'))
      this.ws.onclose = () => this.closeCallback?.()
      this.ws.onmessage = (event) => this.messageCallback?.(JSON.parse(event.data) as PianoWebSocketResponse)
    })
  }

  sendAudio(audio: Float32Array): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(audio.buffer.slice(0))
  }

  close(): void {
    this.ws?.close()
    this.ws = null
  }

  onMessage(callback: (data: PianoWebSocketResponse) => void): void { this.messageCallback = callback }
  onClose(callback: () => void): void { this.closeCallback = callback }
}
