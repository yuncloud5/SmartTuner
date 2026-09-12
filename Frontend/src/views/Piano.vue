<template>
  <main class="piano-view">
    <nav><RouterLink to="/">吉他调音</RouterLink> <span>｜</span> <RouterLink to="/piano">钢琴单音</RouterLink> <span>｜</span> <RouterLink to="/chord">和弦识别</RouterLink> <span>｜</span> <RouterLink to="/practice">和弦练习</RouterLink></nav>
    <h1>钢琴单音识别</h1>
    <p>识别 A0 至 C8 的单个琴键；每次请只弹一个琴键。</p>
    <p class="mode-boundary" role="note">
      同时输入多个琴键时，单音算法可能显示其中一个主频；这不表示和弦识别成功。
    </p>
    <el-button v-if="!connected" type="primary" :loading="connecting" @click="start">开始识别</el-button>
    <el-button v-else type="danger" @click="stop">停止识别</el-button>
    <p v-if="error" class="error">{{ error }}</p>
    <section class="reading">
      <strong>{{ store.isReady ? store.note : '--' }}</strong>
      <span v-if="store.isReady">MIDI {{ store.midiNote }}</span>
      <span>{{ store.isReady ? `${store.frequency.toFixed(1)} Hz · ${store.centsError.toFixed(1)} cents` : '等待单音输入' }}</span>
      <small v-if="store.signalState === 'unstable'">音高波动，请持续按住或弹奏同一琴键</small>
      <small v-else-if="store.signalState === 'silence' && store.isReady">信号暂时中断，保留最近稳定读数</small>
    </section>
    <PianoKeyboard :active-midi="store.midiNote" />
  </main>
</template>

<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { MicrophoneCapture } from '@/audio/microphone'
import { PianoWebSocket } from '@/api/piano_websocket'
import { buildBackendWebSocketUrl } from '@/config/backend'
import { isPianoSilenceResponse } from '@/types/piano'
import PianoKeyboard from '@/components/PianoKeyboard.vue'
import { usePianoStore } from '@/stores/piano'

const store = usePianoStore()
const connected = ref(false)
const connecting = ref(false)
const error = ref<string | null>(null)
let microphone: MicrophoneCapture | null = null
let websocket: PianoWebSocket | null = null
let lifecycleVersion = 0

async function start(): Promise<void> {
  if (connecting.value || connected.value) return
  const version = ++lifecycleVersion
  connecting.value = true
  error.value = null
  try {
    // Reject invalid deployment configuration before acquiring microphone access.
    const websocketUrl = new URL(buildBackendWebSocketUrl('/ws/piano'))
    const currentMicrophone = new MicrophoneCapture()
    let currentWebSocket: PianoWebSocket | null = null
    microphone = currentMicrophone
    const sampleRate = await currentMicrophone.start((frame) => {
      // A late callback from an older capture must never feed a newer socket.
      if (version === lifecycleVersion && microphone === currentMicrophone) {
        currentWebSocket?.sendAudio(frame)
      }
    })
    if (version !== lifecycleVersion || microphone !== currentMicrophone) {
      await currentMicrophone.stop()
      return
    }

    websocketUrl.searchParams.set('sample_rate', String(sampleRate))
    currentWebSocket = new PianoWebSocket(websocketUrl.toString())
    websocket = currentWebSocket
    currentWebSocket.onMessage((data) => {
      if (websocket !== currentWebSocket) return
      if ('error' in data) {
        void failSession(data.error, currentWebSocket)
        return
      }
      if (isPianoSilenceResponse(data)) { store.markSilence(data.clear_display); return }
      if (data.signal_state === 'unstable') {
        store.markUnstable(data)
        return
      }
      store.update(data)
    })
    currentWebSocket.onError(() => {
      void failSession('钢琴识别连接异常，请检查后端服务后重试', currentWebSocket)
    })
    currentWebSocket.onClose(() => {
      void failSession('钢琴识别连接已意外断开，请重新开始识别', currentWebSocket)
    })
    await currentWebSocket.connect()
    if (version !== lifecycleVersion || websocket !== currentWebSocket) return
    connected.value = true
  } catch (cause) {
    if (version === lifecycleVersion) {
      error.value = cause instanceof Error ? cause.message : '无法启动钢琴识别'
      lifecycleVersion++
      await releaseResources()
    }
  } finally {
    if (version === lifecycleVersion) connecting.value = false
  }
}

async function releaseResources(): Promise<void> {
  // 清理前先摘除引用，让显式 close 触发的回调不会递归进入异常清理。
  const currentWebSocket = websocket
  const currentMicrophone = microphone
  websocket = null
  microphone = null
  currentWebSocket?.close()
  await currentMicrophone?.stop()
  connected.value = false
  connecting.value = false
  store.reset()
}

async function failSession(message: string, source: PianoWebSocket): Promise<void> {
  if (websocket !== source) return
  error.value = message
  lifecycleVersion++
  await releaseResources()
}

async function stop(): Promise<void> {
  lifecycleVersion++
  await releaseResources()
}
onUnmounted(() => { void stop() })
</script>

<style scoped>
.piano-view { max-width: 1100px; margin: 0 auto; padding: 20px; text-align: center; }
nav { margin-bottom: 24px; } nav a { color: #0369a1; text-decoration: none; font-weight: 600; }
.mode-boundary { color: #92400e; font-weight: 600; }
.reading { display: grid; gap: 8px; margin: 28px auto 8px; min-height: 100px; } .reading strong { font-size: 52px; } .reading span, .reading small { color: #475569; } .error { color: #dc2626; }
</style>
