/** 仅在浏览器内采集视频，不请求音频，也不保存或发送画面。 */
export class CameraCapture {
  private stream: MediaStream | null = null
  private pending: Promise<MediaStream | null> | null = null
  private version = 0
  private endedHandler: (() => void) | null = null

  constructor(private readonly onEnded: () => void = () => {}) {}

  start(): Promise<MediaStream | null> {
    if (this.stream) return Promise.resolve(this.stream)
    if (this.pending) return this.pending
    const version = ++this.version
    const request = this.acquire(version).finally(() => {
      if (this.pending === request) this.pending = null
    })
    this.pending = request
    return request
  }

  private async acquire(version: number): Promise<MediaStream | null> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前环境无法访问摄像头，请使用 localhost 或 HTTPS 并检查浏览器支持')
    }
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
    } catch (cause) {
      if (version !== this.version) return null
      throw cause
    }
    // 权限弹窗可能在停止或离开页面后才返回。
    if (version !== this.version) {
      stream.getTracks().forEach(track => track.stop())
      return null
    }
    this.stream = stream
    this.endedHandler = () => {
      if (this.stream !== stream) return
      this.stop()
      this.onEnded()
    }
    stream.getVideoTracks().forEach(track => track.addEventListener('ended', this.endedHandler!))
    return stream
  }

  stop(): void {
    this.version++
    this.pending = null
    const stream = this.stream
    this.stream = null
    if (stream) {
      if (this.endedHandler) {
        stream.getVideoTracks().forEach(track => track.removeEventListener('ended', this.endedHandler!))
      }
      stream.getTracks().forEach(track => track.stop())
    }
    this.endedHandler = null
  }
}

export function cameraErrorMessage(cause: unknown): string {
  const name = typeof cause === 'object' && cause !== null && 'name' in cause ? cause.name : ''
  switch (name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
      return '摄像头权限被拒绝，请在浏览器设置中允许访问摄像头'
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return '未找到摄像头，请连接摄像头后重试'
    case 'NotReadableError':
    case 'TrackStartError':
      return '摄像头无法读取，可能被其他程序占用'
    case 'SecurityError':
      return '当前页面无法访问摄像头，请检查安全环境和浏览器权限'
    default:
      return cause instanceof Error ? cause.message : '无法启动摄像头'
  }
}
