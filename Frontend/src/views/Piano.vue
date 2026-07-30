<template>
  <main class="piano-view">
    <nav><RouterLink to="/">吉他调音</RouterLink> <span>｜</span> <RouterLink to="/piano">钢琴单音</RouterLink></nav>
    <h1>钢琴单音识别</h1>
    <p>识别 A0 至 C8 的单个琴键；和弦识别将在后续阶段提供。</p>
    <el-button v-if="!connected" type="primary" :loading="connecting" @click="start">开始识别</el-button>
    <el-button v-else type="danger" @click="stop">停止识别</el-button>
    <p v-if="error" class="error">{{ error }}</p>
    <section class="reading">
      <strong>{{ store.isReady ? store.note : '--' }}</strong>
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
import { isPianoSilenceResponse } from '@/types/piano'
import PianoKeyboard from '@/components/PianoKeyboard.vue'
import { usePianoStore } from '@/stores/piano'

const store = usePianoStore()
const connected = ref(false)
const connecting = ref(false)
const error = ref<string | null>(null)
let microphone: MicrophoneCapture | null = null
let websocket: PianoWebSocket | null = null

async function start(): Promise<void> {
  connecting.value = true
  error.value = null
  try {
    microphone = new MicrophoneCapture()
    const sampleRate = await microphone.start((frame) => websocket?.sendAudio(frame))
    websocket = new PianoWebSocket(`ws://localhost:8000/ws/piano?sample_rate=${sampleRate}`)
    websocket.onMessage((data) => {
      if ('error' in data) { error.value = data.error; return }
      if (isPianoSilenceResponse(data)) { store.markSilence(data.clear_display); return }
      if (data.signal_state === 'stable') store.update(data)
    })
    websocket.onClose(() => { connected.value = false; connecting.value = false })
    await websocket.connect()
    connected.value = true
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法启动钢琴识别'
    await stop()
  } finally { connecting.value = false }
}

async function stop(): Promise<void> {
  websocket?.close(); websocket = null
  await microphone?.stop(); microphone = null
  connected.value = false
  store.reset()
}
onUnmounted(() => { void stop() })
</script>

<style scoped>
.piano-view { max-width: 1100px; margin: 0 auto; padding: 20px; text-align: center; }
nav { margin-bottom: 24px; } nav a { color: #0369a1; text-decoration: none; font-weight: 600; }
.reading { display: grid; gap: 8px; margin: 28px auto 8px; min-height: 100px; } .reading strong { font-size: 52px; } .reading span, .reading small { color: #475569; } .error { color: #dc2626; }
</style>
