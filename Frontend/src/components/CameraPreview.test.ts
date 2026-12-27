import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import CameraPreview from './CameraPreview.vue'

function makeStream() {
  const track = Object.assign(new EventTarget(), { stop: vi.fn() })
  const stream = {
    getTracks: () => [track],
    getVideoTracks: () => [track],
  } as unknown as MediaStream
  return { stream, track }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('摄像头预览', () => {
  it('手动开启、播放和关闭预览', async () => {
    const { stream, track } = makeStream()
    const getUserMedia = vi.fn().mockResolvedValue(stream)
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
    const wrapper = mount(CameraPreview)
    expect(getUserMedia).not.toHaveBeenCalled()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    const video = wrapper.get('video').element as HTMLVideoElement
    expect(video.srcObject).toBe(stream)
    expect(play).toHaveBeenCalled()
    await wrapper.get('button').trigger('click')
    expect(video.srcObject).toBeNull()
    expect(track.stop).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('显示权限错误，设备断开后可重新开启', async () => {
    const { stream, track } = makeStream()
    const getUserMedia = vi.fn()
      .mockRejectedValueOnce({ name: 'NotAllowedError' })
      .mockResolvedValueOnce(stream)
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
    const wrapper = mount(CameraPreview)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('权限被拒绝')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    track.dispatchEvent(new Event('ended'))
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('已断开')
    expect(wrapper.get('button').text()).toContain('开启摄像头')
    wrapper.unmount()
  })

  it('离开页面后释放迟到的摄像头流', async () => {
    const { stream, track } = makeStream()
    let resolve!: (value: MediaStream) => void
    const pending = new Promise<MediaStream>(done => { resolve = done })
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockReturnValue(pending) } })
    const wrapper = mount(CameraPreview)
    await wrapper.get('button').trigger('click')
    expect(wrapper.get('button').text()).toContain('取消开启')
    wrapper.unmount()
    resolve(stream)
    await flushPromises()
    expect(track.stop).toHaveBeenCalledOnce()
  })

  it('播放失败时提供重试，停止时清除提示', async () => {
    const { stream, track } = makeStream()
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) } })
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play')
      .mockRejectedValueOnce(new Error('blocked')).mockResolvedValueOnce()
    const wrapper = mount(CameraPreview)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('无法播放')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(play).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
    expect(track.stop).toHaveBeenCalledOnce()
  })
})
