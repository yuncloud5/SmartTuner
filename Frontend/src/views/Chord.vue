<template>
  <main class="chord-view">
    <nav>
      <RouterLink to="/">吉他调音</RouterLink><span>｜</span>
      <RouterLink to="/piano">钢琴单音</RouterLink><span>｜</span>
      <RouterLink to="/chord">和弦识别</RouterLink><span>｜</span>
      <RouterLink to="/practice">和弦练习</RouterLink>
    </nav>
    <h1>实时和弦识别</h1>
    <p>当前基线支持十二个根音的大小三和弦，共 24 类。</p>
    <p class="mode-boundary" role="note">
      请同时、持续弹响和弦组成音；单音、七和弦及转位可能被判为“不确定”，不会强行更新主显示。
    </p>

    <p class="connection-state" aria-live="polite">连接状态：{{ connectionText }}</p>
    <el-button v-if="!connected" type="primary" :loading="connecting" @click="start">
      {{ connecting ? '连接中...' : '开始识别' }}
    </el-button>
    <el-button v-else type="danger" @click="stop">停止识别</el-button>
    <p v-if="error" class="error">{{ error }}</p>

    <section class="chord-reading" aria-live="polite">
      <strong>{{ stableChordText }}</strong>
      <span v-if="store.isReady">根音 {{ store.root }} · {{ qualityText(store.quality) }}</span>
      <span v-if="store.isReady">置信度 {{ (store.confidence * 100).toFixed(1) }}%</span>
      <span>稳定状态：{{ signalStateText }} · 已获 {{ store.sampleCount }} 票（门槛 3）</span>
      <small v-if="store.signalState === 'unstable' && store.candidateRoot">
        候选：{{ chordText(store.candidateRoot, store.candidateQuality) }}（{{ (store.candidateConfidence * 100).toFixed(1) }}%），继续保持当前手型
      </small>
      <small v-else-if="store.signalState === 'unstable'">
        信号尚未形成可靠和弦{{ rejectionText ? `：${rejectionText}` : '' }}
      </small>
      <small v-else-if="store.signalState === 'silence' && store.isReady">
        短静音期间保留最近稳定和弦；持续静音后自动清除
      </small>
    </section>

    <section v-if="store.candidates.length" class="candidates" aria-label="候选和弦">
      <h2>本窗口候选</h2>
      <ol>
        <li v-for="candidate in store.candidates" :key="candidate.label">
          {{ chordText(candidate.root, candidate.quality) }} · 相似度 {{ (candidate.similarity * 100).toFixed(1) }}%
        </li>
      </ol>
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ChordWebSocket } from '@/api/chord_websocket'
import { MicrophoneCapture } from '@/audio/microphone'
import { buildBackendWebSocketUrl } from '@/config/backend'
import { useChordStore } from '@/stores/chord'
import type { ChordQuality } from '@/types/chord'

const store = useChordStore()
const connected = ref(false)
const connecting = ref(false)
const error = ref<string | null>(null)
let microphone: MicrophoneCapture | null = null
let websocket: ChordWebSocket | null = null
let lifecycleVersion = 0

const connectionText = computed(() => connected.value ? '已连接' : connecting.value ? '连接中' : '未连接')
const stableChordText = computed(() => store.isReady ? chordText(store.root, store.quality) : '未形成稳定和弦')
const signalStateText = computed(() => ({ stable: '稳定', unstable: '不稳定', silence: '静音' }[store.signalState]))
const rejectionText = computed(() => ({
  ambiguous: '候选过于接近',
  low_confidence: '置信度不足',
  low_chord_tone_ratio: '和弦组成音占比不足',
  low_spectral_energy: '有效频谱能量不足',
}[store.rejectionReason] ?? ''))

function qualityText(quality: ChordQuality | undefined): string {
  return quality === 'major' ? '大三和弦' : quality === 'minor' ? '小三和弦' : ''
}

function chordText(root: string, quality: ChordQuality | undefined): string {
  return root && quality ? `${root} ${qualityText(quality)}` : '未形成稳定和弦'
}

async function start(): Promise<void> {
  if (connecting.value || connected.value || microphone !== null || websocket !== null) return
  const version = ++lifecycleVersion
  connecting.value = true
  error.value = null
  try {
    // Deployment configuration is deterministic, so validate it before
    // opening a privacy-sensitive microphone permission prompt.
    const websocketUrl = new URL(buildBackendWebSocketUrl('/ws/chord'))
    const currentMicrophone = new MicrophoneCapture()
    let currentWebSocket: ChordWebSocket | null = null
    microphone = currentMicrophone
    const sampleRate = await currentMicrophone.start((frame) => {
      if (version === lifecycleVersion && microphone === currentMicrophone) {
        currentWebSocket?.sendAudio(frame)
      }
    })
    if (version !== lifecycleVersion || microphone !== currentMicrophone) {
      await currentMicrophone.stop()
      return
    }

    websocketUrl.searchParams.set('sample_rate', String(sampleRate))
    currentWebSocket = new ChordWebSocket(websocketUrl.toString())
    websocket = currentWebSocket
    currentWebSocket.onMessage((data) => {
      if (version !== lifecycleVersion || websocket !== currentWebSocket) return
      if ('error' in data) {
        void failSession(data.error, currentWebSocket)
        return
      }
      store.apply(data)
    })
    currentWebSocket.onError(() => {
      void failSession('和弦识别连接异常，请检查后端服务后重试', currentWebSocket)
    })
    currentWebSocket.onClose(() => {
      void failSession('和弦识别连接已意外断开，请重新开始识别', currentWebSocket)
    })
    await currentWebSocket.connect()
    if (version !== lifecycleVersion || websocket !== currentWebSocket) return
    connected.value = true
  } catch (cause) {
    if (version === lifecycleVersion) {
      error.value = cause instanceof Error ? cause.message : '无法启动和弦识别'
      lifecycleVersion++
      await releaseResources()
    }
  } finally {
    if (version === lifecycleVersion) connecting.value = false
  }
}

async function releaseResources(): Promise<void> {
  // Drop references first so an explicit socket close cannot recursively run
  // the remote-close cleanup path.
  const currentWebSocket = websocket
  const currentMicrophone = microphone
  websocket = null
  microphone = null
  connected.value = false
  connecting.value = false
  // Shared Pinia state must be cleared before awaiting device shutdown.  A
  // delayed stop from an unmounted view must not erase a newer view's result.
  store.reset()
  currentWebSocket?.close()
  await currentMicrophone?.stop()
}

async function failSession(message: string, source: ChordWebSocket): Promise<void> {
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
.chord-view { max-width: 860px; margin: 0 auto; padding: 20px; text-align: center; }
nav { margin-bottom: 24px; }
nav a { color: #0369a1; text-decoration: none; font-weight: 600; }
.mode-boundary { color: #92400e; font-weight: 600; }
.connection-state { color: #475569; }
.chord-reading { display: grid; gap: 9px; margin: 30px auto 12px; min-height: 160px; }
.chord-reading strong { font-size: 48px; }
.chord-reading span, .chord-reading small { color: #475569; }
.candidates { max-width: 460px; margin: 24px auto; padding: 16px 24px; text-align: left; background: rgb(255 255 255 / 65%); border-radius: 12px; }
.candidates h2 { margin-top: 0; font-size: 18px; }
.candidates li { margin: 6px 0; }
.error { color: #dc2626; }
</style>
