import { isPianoWebSocketResponse, PianoWebSocketResponse } from '@/types/piano'
import { encodeFloat32LittleEndian } from '@/audio/pcm'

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
        if (this.ws !== socket) return
        this.errorCallback?.(event)
        rejectOnce(new Error('钢琴识别服务连接失败'))
      }
      socket.onclose = () => {
        const isCurrent = this.ws === socket
        if (isCurrent) this.ws = null
        rejectOnce(new Error('钢琴识别连接已在建立前关闭'))
        if (isCurrent) this.closeCallback?.()
      }
      socket.onmessage = (event) => {
        if (this.ws !== socket) return
        try {
          const data: unknown = JSON.parse(event.data)
          if (!isPianoWebSocketResponse(data)) {
            throw new Error('钢琴识别服务响应格式无效')
          }
          this.messageCallback?.(data)
        } catch {
          this.errorCallback?.(new Error('钢琴识别服务响应格式无效'))
        }
      }
    })
  }

  sendAudio(audio: Float32Array): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(encodeFloat32LittleEndian(audio))
    }
  }

  close(): void {
    const socket = this.ws
    socket?.close()
  }

  onMessage(callback: (data: PianoWebSocketResponse) => void): void { this.messageCallback = callback }
  onClose(callback: () => void): void { this.closeCallback = callback }
  onError(callback: (error: Error | Event) => void): void { this.errorCallback = callback }
}
