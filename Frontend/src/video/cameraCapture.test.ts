import { afterEach, describe, expect, it, vi } from 'vitest'
import { CameraCapture, cameraErrorMessage } from './cameraCapture'

function makeStream() {
  const track = Object.assign(new EventTarget(), { stop: vi.fn() })
  const stream = {
    getTracks: () => [track],
    getVideoTracks: () => [track],
  } as unknown as MediaStream
  return { stream, track }
}

function mockDevices(getUserMedia: ReturnType<typeof vi.fn>) {
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
}

afterEach(() => { vi.unstubAllGlobals() })

describe('摄像头采集生命周期', () => {
  it('只申请视频，复用进行中的请求并停止轨道', async () => {
    const { stream, track } = makeStream()
    const getUserMedia = vi.fn().mockResolvedValue(stream)
    mockDevices(getUserMedia)
    const capture = new CameraCapture()
    const first = capture.start()
    expect(capture.start()).toBe(first)
    expect(await first).toBe(stream)
    expect(await capture.start()).toBe(stream)
    expect(getUserMedia).toHaveBeenCalledExactlyOnceWith({ video: true, audio: false })
    capture.stop()
    capture.stop()
    expect(track.stop).toHaveBeenCalledTimes(1)
  })

  it('取消权限请求后释放迟到的流，并保留新会话', async () => {
    const old = makeStream()
    const next = makeStream()
    let resolveOld!: (stream: MediaStream) => void
    const pending = new Promise<MediaStream>(resolve => { resolveOld = resolve })
    mockDevices(vi.fn().mockReturnValueOnce(pending).mockResolvedValueOnce(next.stream))
    const capture = new CameraCapture()
    const first = capture.start()
    capture.stop()
    expect(await capture.start()).toBe(next.stream)
    resolveOld(old.stream)
    expect(await first).toBeNull()
    expect(old.track.stop).toHaveBeenCalledOnce()
    expect(next.track.stop).not.toHaveBeenCalled()
    capture.stop()
    expect(next.track.stop).toHaveBeenCalledOnce()
  })

  it('设备断开时释放流并通知调用方', async () => {
    const { stream, track } = makeStream()
    mockDevices(vi.fn().mockResolvedValue(stream))
    const onEnded = vi.fn()
    const capture = new CameraCapture(onEnded)
    await capture.start()
    track.dispatchEvent(new Event('ended'))
    track.dispatchEvent(new Event('ended'))
    expect(onEnded).toHaveBeenCalledOnce()
    expect(track.stop).toHaveBeenCalledOnce()
  })

  it('权限失败后允许重试，取消后的拒绝不抛出', async () => {
    const denied = Object.assign(new Error('denied'), { name: 'NotAllowedError' })
    const { stream } = makeStream()
    mockDevices(vi.fn().mockRejectedValueOnce(denied).mockResolvedValueOnce(stream))
    const capture = new CameraCapture()
    await expect(capture.start()).rejects.toBe(denied)
    expect(cameraErrorMessage(denied)).toContain('权限被拒绝')
    expect(await capture.start()).toBe(stream)
    capture.stop()

    let reject!: (cause: unknown) => void
    mockDevices(vi.fn().mockReturnValue(new Promise((_, rejectPromise) => { reject = rejectPromise })))
    const pending = capture.start()
    capture.stop()
    reject(denied)
    expect(await pending).toBeNull()
  })

  it('区分设备缺失、占用及浏览器不支持', async () => {
    vi.stubGlobal('navigator', {})
    await expect(new CameraCapture().start()).rejects.toThrow('无法访问摄像头')
    expect(cameraErrorMessage({ name: 'NotFoundError' })).toContain('未找到')
    expect(cameraErrorMessage({ name: 'NotReadableError' })).toContain('占用')
    expect(cameraErrorMessage({ name: 'SecurityError' })).toContain('权限')
  })
})
