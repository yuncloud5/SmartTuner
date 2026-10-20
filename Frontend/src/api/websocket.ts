import { isWebSocketResponse, WebSocketResponse } from '@/types/tuner'
import { encodeFloat32LittleEndian } from '@/audio/pcm'

export class TunerWebSocket {
  private ws: WebSocket | null = null
  private url: string
  private reconnectAttempts: number = 0
  private maxReconnectAttempts: number = 5
  private reconnectDelay: number = 1000
  private shouldReconnect: boolean = false
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private connectPromise: Promise<void> | null = null
  private rejectPendingConnect: ((reason?: unknown) => void) | null = null
  private onMessageCallback: ((data: WebSocketResponse) => void) | null = null
  private onErrorCallback: ((error: Error | Event) => void) | null = null
  private onOpenCallback: (() => void) | null = null
  private onCloseCallback: (() => void) | null = null

  constructor(url: string) {
    this.url = url
  }

  /**
   * 建立WebSocket连接
   */
  connect(): Promise<void> {
    // A manual connect supersedes an already scheduled retry. Keeping only one
    // timer prevents two sockets from being created for the same client.
    this.clearReconnectTimer()
    this.shouldReconnect = true
    if (this.ws?.readyState === WebSocket.OPEN) {
      return Promise.resolve()
    }
    if (this.ws?.readyState === WebSocket.CONNECTING) {
      return this.connectPromise
        ?? Promise.reject(new Error('WebSocket connection is already in progress'))
    }

    let socket: WebSocket
    try {
      socket = new WebSocket(this.url)
      this.ws = socket
    } catch (error) {
      console.error('Failed to create WebSocket connection:', error)
      return Promise.reject(error)
    }

    const connection = new Promise<void>((resolve, reject) => {
      this.rejectPendingConnect = reject

      socket.onopen = () => {
        if (this.ws !== socket) return
        this.clearPendingConnect()
        this.reconnectAttempts = 0
        console.log('WebSocket connected to tuner service')
        if (this.onOpenCallback) {
          this.onOpenCallback()
        }
        resolve()
      }

      socket.onmessage = (event) => {
        if (this.ws !== socket) return
        try {
          const data: unknown = JSON.parse(event.data)
          if (!isWebSocketResponse(data)) {
            throw new Error('调音服务响应格式无效')
          }
          if (this.onMessageCallback) {
            this.onMessageCallback(data)
          }
        } catch (error) {
          console.error('Failed to parse WebSocket message:', error)
          this.onErrorCallback?.(
            error instanceof Error ? error : new Error('调音服务响应格式无效')
          )
        }
      }

      socket.onerror = (error) => {
        if (this.ws !== socket) return
        this.clearPendingConnect()
        console.error('WebSocket error:', error)
        if (this.onErrorCallback) {
          this.onErrorCallback(error)
        }
        reject(error)
      }

      socket.onclose = () => {
        if (this.ws !== socket) return
        this.ws = null
        this.clearPendingConnect()
        console.log('WebSocket disconnected')
        if (this.onCloseCallback) {
          this.onCloseCallback()
        }
        if (this.shouldReconnect) {
          this.attemptReconnect()
        }
        reject(new Error('WebSocket closed before the connection was established'))
      }
    })
    this.connectPromise = connection
    return connection
  }

  /**
   * 尝试自动重连
   */
  private attemptReconnect(): void {
    if (!this.shouldReconnect || this.reconnectTimer !== null) return

    if (this.reconnectAttempts < this.maxReconnectAttempts) {
      this.reconnectAttempts++
      console.log(`Attempting to reconnect... (${this.reconnectAttempts}/${this.maxReconnectAttempts})`)

      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null
        // close() may have run while this retry was waiting.
        if (!this.shouldReconnect) return
        this.connect().catch(() => {
          // 继续重试直到达到最大次数
        })
      }, this.reconnectDelay * this.reconnectAttempts)
    } else {
      console.error('Max reconnection attempts reached')
    }
  }

  /**
   * 发送音频数据到后端
   * @param audioData Float32Array格式的PCM音频数据
   */
  sendAudio(audioData: Float32Array): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      console.warn('WebSocket is not connected, cannot send audio data')
      return
    }

    this.ws.send(encodeFloat32LittleEndian(audioData))
  }

  /**
   * 关闭WebSocket连接
   */
  close(): void {
    this.shouldReconnect = false
    this.reconnectAttempts = 0
    this.clearReconnectTimer()
    const currentSocket = this.ws
    const rejectPendingConnect = this.rejectPendingConnect
    this.ws = null
    this.clearPendingConnect()
    rejectPendingConnect?.(new Error('WebSocket connection closed by the client'))
    currentSocket?.close()
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer === null) return
    clearTimeout(this.reconnectTimer)
    this.reconnectTimer = null
  }

  private clearPendingConnect(): void {
    this.connectPromise = null
    this.rejectPendingConnect = null
  }

  /**
   * 设置消息回调
   */
  onMessage(callback: (data: WebSocketResponse) => void): void {
    this.onMessageCallback = callback
  }

  /**
   * 设置错误回调
   */
  onError(callback: (error: Error | Event) => void): void {
    this.onErrorCallback = callback
  }

  /**
   * 设置连接打开回调
   */
  onOpen(callback: () => void): void {
    this.onOpenCallback = callback
  }

  /**
   * 设置连接关闭回调
   */
  onClose(callback: () => void): void {
    this.onCloseCallback = callback
  }

  /**
   * 检查连接状态
   */
  isConnected(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN
  }
}
