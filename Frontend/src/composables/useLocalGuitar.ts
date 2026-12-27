import { onUnmounted, ref } from 'vue'
import { MicrophoneCapture } from '@/audio/microphone'
import { LocalGuitarAnalyzer } from '@/audio/local/localGuitarAnalyzer'
import type { GuitarMode, GuitarResults } from '@/audio/local/guitarAnalysis.worker'

export function useLocalGuitar<M extends GuitarMode>(
  mode: M, onResult: (result: GuitarResults[M]) => void, onStop?: () => void,
) {
  const connected = ref(false)
  const connecting = ref(false)
  const error = ref<string | null>(null)
  let microphone: MicrophoneCapture | null = null
  let analyzer: LocalGuitarAnalyzer<M> | null = null
  let version = 0

  async function stop(): Promise<void> {
    version++
    const currentMicrophone = microphone
    microphone = null
    const currentAnalyzer = analyzer
    analyzer = null
    currentAnalyzer?.stop()
    connected.value = false
    connecting.value = false
    onStop?.()
    await currentMicrophone?.stop()
  }

  async function start(notes: readonly string[] = []): Promise<boolean> {
    if (connected.value || connecting.value) return false
    const session = ++version
    connecting.value = true
    error.value = null
    const currentMicrophone = new MicrophoneCapture()
    let currentAnalyzer: LocalGuitarAnalyzer<M> | null = null
    microphone = currentMicrophone
    try {
      const rate = await currentMicrophone.start(frame => {
        if (session === version && analyzer === currentAnalyzer) currentAnalyzer?.push(frame)
      })
      if (session !== version || microphone !== currentMicrophone) {
        await currentMicrophone.stop()
        return false
      }
      currentAnalyzer = new LocalGuitarAnalyzer(mode, rate, notes, result => {
        if (session === version && analyzer === currentAnalyzer) onResult(result)
      }, message => {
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
        error.value = cause instanceof Error ? cause.message : '无法启动本地吉他识别'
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
