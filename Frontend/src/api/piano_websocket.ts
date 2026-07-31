import { PianoWebSocketResponse } from '@/types/piano'

export class PianoWebSocket {
  private ws: WebSocket | null = null
  private readonly url: string
  private messageCallback: ((data: PianoWebSocketResponse) => void) | null = null
  private closeCallback: (() => void) | null = null
  private errorCallback: ((error: Error | Event) => void) | null = null

  constructor(url: string) {
    this.url = url
  }

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(this.url)
      this.ws = socket
      socket.onopen = () => resolve()
      socket.onerror = (event) => {
        this.errorCallback?.(event)
        reject(new Error('钢琴识别服务连接失败'))
      }
      socket.onclose = () => {
        if (this.ws === socket) this.ws = null
        this.closeCallback?.()
      }
      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as PianoWebSocketResponse
          this.messageCallback?.(data)
        } catch {
          this.errorCallback?.(new Error('钢琴识别服务响应格式无效'))
        }
      }
    })
  }

  sendAudio(audio: Float32Array): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(audio.buffer.slice(audio.byteOffset, audio.byteOffset + audio.byteLength))
    }
  }

  close(): void {
    const socket = this.ws
    this.ws = null
    socket?.close()
  }

  onMessage(callback: (data: PianoWebSocketResponse) => void): void { this.messageCallback = callback }
  onClose(callback: () => void): void { this.closeCallback = callback }
  onError(callback: (error: Error | Event) => void): void { this.errorCallback = callback }
}
