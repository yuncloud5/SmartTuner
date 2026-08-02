import { ChordWebSocketResponse, isChordWebSocketResponse } from '@/types/chord'

export class ChordWebSocket {
  private ws: WebSocket | null = null
  private readonly url: string
  private messageCallback: ((data: ChordWebSocketResponse) => void) | null = null
  private closeCallback: (() => void) | null = null
  private errorCallback: ((error: Error | Event) => void) | null = null

  constructor(url: string) {
    this.url = url
  }

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(this.url)
      this.ws = socket
      let settled = false
      const resolveOnce = (): void => {
        if (settled) return
        settled = true
        resolve()
      }
      const rejectOnce = (error: Error): void => {
        if (settled) return
        settled = true
        reject(error)
      }
      socket.onopen = () => {
        if (this.ws !== socket) return
        resolveOnce()
      }
      socket.onerror = (event) => {
        this.errorCallback?.(event)
        rejectOnce(new Error('和弦识别服务连接失败'))
      }
      socket.onclose = () => {
        if (this.ws === socket) this.ws = null
        rejectOnce(new Error('和弦识别连接已在建立前关闭'))
        this.closeCallback?.()
      }
      socket.onmessage = (event) => {
        try {
          const data: unknown = JSON.parse(event.data)
          if (!isChordWebSocketResponse(data)) throw new Error('schema mismatch')
          this.messageCallback?.(data)
        } catch {
          this.errorCallback?.(new Error('和弦识别服务响应格式无效'))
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

  onMessage(callback: (data: ChordWebSocketResponse) => void): void { this.messageCallback = callback }
  onClose(callback: () => void): void { this.closeCallback = callback }
  onError(callback: (error: Error | Event) => void): void { this.errorCallback = callback }
}
