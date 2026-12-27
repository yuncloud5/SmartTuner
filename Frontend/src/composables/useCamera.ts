import { onUnmounted, ref, shallowRef } from 'vue'
import { CameraCapture, cameraErrorMessage } from '@/video/cameraCapture'

/** 维护摄像头预览状态，并隔离已取消会话的异步结果。 */
export function useCamera() {
  const stream = shallowRef<MediaStream | null>(null)
  const starting = ref(false)
  const error = ref<string | null>(null)
  let version = 0
  const capture = new CameraCapture(() => {
    version++
    stream.value = null
    starting.value = false
    error.value = '摄像头已断开，请检查设备后重新开启'
  })

  function stop(): void {
    version++
    capture.stop()
    stream.value = null
    starting.value = false
  }

  async function start(): Promise<void> {
    if (starting.value || stream.value) return
    const session = ++version
    starting.value = true
    error.value = null
    try {
      const result = await capture.start()
      if (session === version) stream.value = result
    } catch (cause) {
      if (session === version) error.value = cameraErrorMessage(cause)
    } finally {
      if (session === version) starting.value = false
    }
  }

  onUnmounted(stop)
  return { stream, starting, error, start, stop }
}
