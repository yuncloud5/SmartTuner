import { onUnmounted, ref } from 'vue'
import { MicrophoneCapture } from '@/audio/microphone'
import { LocalPianoAnalyzer } from '@/audio/piano/localAnalyzer'
import type { PianoObservation } from '@/audio/piano/pianoStream'

/** 管理钢琴本地识别的采集、Worker 和会话生命周期。 */
export function useLocalPiano(onResult: (result: PianoObservation) => void, onStop?: () => void) {
  const connected = ref(false)
  const connecting = ref(false)
  const error = ref<string | null>(null)
  let microphone: MicrophoneCapture | null = null
  let analyzer: LocalPianoAnalyzer | null = null
  let version = 0

  async function stop(): Promise<void> {
    version++
    const currentMicrophone = microphone
    const currentAnalyzer = analyzer
    microphone = null
    analyzer = null
    currentAnalyzer?.stop()
    connected.value = false
    connecting.value = false
    onStop?.()
    await currentMicrophone?.stop()
  }

  async function start(): Promise<boolean> {
    if (connected.value || connecting.value) return false
    const session = ++version
    connecting.value = true
    error.value = null
    const currentMicrophone = new MicrophoneCapture()
    let currentAnalyzer: LocalPianoAnalyzer | null = null
    microphone = currentMicrophone
    try {
      const sampleRate = await currentMicrophone.start((frame) => {
        if (session === version && analyzer === currentAnalyzer) currentAnalyzer?.push(frame)
      })
      // 授权可能在页面退出后才完成，释放迟到的采集资源。
      if (session !== version || microphone !== currentMicrophone) {
        await currentMicrophone.stop()
        return false
      }
      currentAnalyzer = new LocalPianoAnalyzer(sampleRate, (result) => {
        if (session === version && analyzer === currentAnalyzer) onResult(result)
      }, (message) => {
        if (session === version && analyzer === currentAnalyzer) {
          error.value = message
          void stop()
        }
      })
      analyzer = currentAnalyzer
      connected.value = true
      return true
    } catch (cause) {
      if (session === version) {
        error.value = cause instanceof Error ? cause.message : '无法启动钢琴识别'
        await stop()
      }
      return false
    } finally {
      if (session === version) connecting.value = false
    }
  }

  onUnmounted(() => { void stop() })
  return { connected, connecting, error, start, stop }
}
