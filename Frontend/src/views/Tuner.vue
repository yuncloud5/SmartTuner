<template>
  <div class="tuner-view">
    <nav><RouterLink to="/">吉他调音</RouterLink> <span>｜</span> <RouterLink to="/piano">钢琴单音</RouterLink> <span>｜</span> <RouterLink to="/chord">和弦识别</RouterLink> <span>｜</span> <RouterLink to="/practice">和弦练习</RouterLink></nav>
    <h1>SmartTuner - 智能乐器调音器</h1>

    <div v-if="!isConnected" class="connection-status">
      <section class="tuning-settings" aria-labelledby="tuning-settings-title">
        <h2 id="tuning-settings-title">目标调弦</h2>
        <p>选择预设，或逐根弦设置本次调音的目标音符（按 1 弦高音至 6 弦低音）。</p>
        <label class="preset-selector">
          预设
          <select v-model="selectedPreset">
            <option value="standard">标准吉他（6→1：E A D G B E）</option>
            <option value="drop_d">Drop D（6→1：D A D G B E）</option>
            <option value="open_g">Open G（6→1：D G D G B D）</option>
            <option value="custom">自定义</option>
          </select>
        </label>
        <p class="active-targets">当前目标（1→6）：{{ activeTargetNotes.join(' · ') }}</p>
        <div v-if="selectedPreset === 'custom'" class="custom-targets">
          <label v-for="(_, index) in customTargetNotes" :key="index">
            第 {{ index + 1 }} 弦{{ index === 0 ? '（高音）' : index === 5 ? '（低音）' : '' }}
            <select v-model="customTargetNotes[index]" @change="persistCustomTuning">
              <option v-for="note in noteOptions" :key="note" :value="note">{{ note }}</option>
            </select>
          </label>
        </div>
      </section>
      <el-button type="primary" @click="connectWebSocket" :loading="connecting">
        {{ connecting ? '连接中...' : '开始调音' }}
      </el-button>
      <p v-if="connectionError" class="error-message">{{ connectionError }}</p>
    </div>
    
    <div v-else class="tuner-content">
      <el-button type="danger" @click="disconnectWebSocket">停止调音</el-button>
      <p class="active-targets">本次目标（1→6）：{{ activeTargetNotes.join(' · ') }}</p>
      <el-alert v-if="reconnecting" type="warning" :closable="false">
        连接中断，正在自动重连；如需结束本次会话，请点击“停止调音”
      </el-alert>
      
      <div class="tuner-display">
        <NoteDisplay />
        <PitchMeter :cents-error="tunerStore.cents_error" />
      </div>
      
      <div v-if="tunerStore.isSilence" class="silence-message">
        <el-alert type="info" :closable="false">
          未检测到音频信号，请确保麦克风已启用并发出声音
        </el-alert>
      </div>
      <div v-else-if="tunerStore.signalState === 'unstable'" class="silence-message">
        <el-alert type="warning" :closable="false">
          音高仍在波动，请持续、平稳地拨响同一根弦
        </el-alert>
      </div>
      <div v-else-if="tunerStore.signalState === 'silence'" class="silence-message">
        <el-alert type="info" :closable="false">
          信号暂时中断，正在保留最近一次稳定读数
        </el-alert>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useTunerStore } from '@/stores/tuner'
import { TunerWebSocket } from '@/api/websocket'
import { buildBackendWebSocketUrl } from '@/config/backend'
import { isSilenceResponse } from '@/types/tuner'
import { MicrophoneCapture } from '@/audio/microphone'
import NoteDisplay from '@/components/NoteDisplay.vue'
import PitchMeter from '@/components/PitchMeter.vue'

const tunerStore = useTunerStore()
const isConnected = ref(false)
const connecting = ref(false)
const reconnecting = ref(false)
const connectionError = ref<string | null>(null)

type TuningPreset = 'standard' | 'drop_d' | 'open_g' | 'custom'

const tuningPresets: Record<Exclude<TuningPreset, 'custom'>, string[]> = {
  standard: ['E4', 'B3', 'G3', 'D3', 'A2', 'E2'],
  drop_d: ['E4', 'B3', 'G3', 'D3', 'A2', 'D2'],
  open_g: ['D4', 'B3', 'G3', 'D3', 'G2', 'D2']
}
const customTuningStorageKey = 'smarttuner.custom-target-notes'
const noteOptions = [1, 2, 3, 4, 5]
  .flatMap((octave) => ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    .map((pitchClass) => `${pitchClass}${octave}`))
const selectedPreset = ref<TuningPreset>('standard')
const customTargetNotes = ref<string[]>(loadCustomTargetNotes())
const activeTargetNotes = computed(() => (
  selectedPreset.value === 'custom'
    ? customTargetNotes.value
    : tuningPresets[selectedPreset.value]
))

let websocket: TunerWebSocket | null = null
let microphone: MicrophoneCapture | null = null
let lifecycleVersion = 0

function loadCustomTargetNotes(): string[] {
  try {
    const savedValue = localStorage.getItem(customTuningStorageKey)
    const parsedValue: unknown = savedValue ? JSON.parse(savedValue) : null
    if (
      Array.isArray(parsedValue)
      && parsedValue.length === 6
      && parsedValue.every((note) => typeof note === 'string' && noteOptions.includes(note))
    ) {
      return parsedValue
    }
  } catch {
    // 损坏的本地配置不影响本次调音，回退到标准调弦。
  }
  return [...tuningPresets.standard]
}

function persistCustomTuning(): void {
  try {
    localStorage.setItem(customTuningStorageKey, JSON.stringify(customTargetNotes.value))
  } catch {
    // 存储不可用时保留本次页面会话中的配置。
  }
}

watch(selectedPreset, (preset) => {
  if (preset === 'custom') persistCustomTuning()
})

// 连接WebSocket
const connectWebSocket = async () => {
  // 麦克风授权期间 websocket 尚未创建，仍需阻止重复点击开启第二个会话。
  if (
    connecting.value
    || isConnected.value
    || reconnecting.value
    || websocket !== null
    || microphone !== null
  ) {
    return
  }
  const version = ++lifecycleVersion
  connecting.value = true
  connectionError.value = null
  
  try {
    // Validate deterministic deployment configuration before asking the user
    // for microphone access. The query is added after the real sample rate is known.
    const websocketUrl = new URL(buildBackendWebSocketUrl('/ws/tuner'))
    const currentMicrophone = new MicrophoneCapture()
    let currentWebSocket: TunerWebSocket | null = null
    microphone = currentMicrophone
    const sampleRate = await currentMicrophone.start((audioFrame) => {
      if (version === lifecycleVersion && microphone === currentMicrophone) {
        currentWebSocket?.sendAudio(audioFrame)
      }
    })
    if (version !== lifecycleVersion || microphone !== currentMicrophone) {
      // stop() may have run while getUserMedia was pending; stop again after
      // start resolves so any late-acquired browser resources are released.
      await currentMicrophone.stop()
      return
    }

    const query = new URLSearchParams({ sample_rate: String(sampleRate) })
    // 标准吉他保持原始 URL；仅非标准预设传递目标音符。
    if (selectedPreset.value !== 'standard') {
      query.set('target_notes', JSON.stringify(activeTargetNotes.value))
    }
    websocketUrl.search = query.toString()
    currentWebSocket = new TunerWebSocket(websocketUrl.toString())
    websocket = currentWebSocket
    
    currentWebSocket.onOpen(() => {
      if (version !== lifecycleVersion || websocket !== currentWebSocket) return
      isConnected.value = true
      connecting.value = false
      reconnecting.value = false
      console.log('WebSocket connected successfully')
    })
    
    currentWebSocket.onMessage((data) => {
      if (version !== lifecycleVersion || websocket !== currentWebSocket) return
      if ('error' in data) {
        void failSession(data.error, currentWebSocket, version)
        return
      }
      // 成功结果同样含有 silence:false；静音消息是否清屏由后端防抖结果决定。
      if (isSilenceResponse(data)) {
        tunerStore.handleSilence(data.clear_display)
        return
      }
      if (data.signal_state === 'unstable') {
        tunerStore.markUnstable(data)
        return
      }
      tunerStore.updateResult(data)
    })
    
    currentWebSocket.onError((error) => {
      if (version !== lifecycleVersion || websocket !== currentWebSocket) return
      console.error('WebSocket error:', error)
      void failSession('连接失败，请检查后端服务是否运行', currentWebSocket, version)
    })
    
    currentWebSocket.onClose(() => {
      if (version !== lifecycleVersion || websocket !== currentWebSocket) return
      // 非显式关闭保留 TunerWebSocket 自身的自动重连及当前麦克风会话。
      // 会话仍然存活，所以继续展示“停止调音”，避免用户误建第二个会话。
      reconnecting.value = true
      connecting.value = false
    })
    
    await currentWebSocket.connect()
  } catch (error) {
    if (version === lifecycleVersion) {
      console.error('Failed to connect WebSocket:', error)
      connectionError.value = error instanceof Error && (
        error.message.includes('麦克风')
        || error.message.startsWith('VITE_BACKEND_WS_ORIGIN')
      )
        ? error.message
        : '连接失败，请检查麦克风权限、网络和后端服务'
      lifecycleVersion++
      await releaseResources()
      isConnected.value = false
      connecting.value = false
      reconnecting.value = false
    }
  }
}

async function releaseResources(): Promise<void> {
  // 先摘除引用，确保错误回调与 connect() rejection 并发清理时仍只释放一次。
  const currentWebSocket = websocket
  const currentMicrophone = microphone
  websocket = null
  microphone = null
  reconnecting.value = false
  currentWebSocket?.close()
  await currentMicrophone?.stop()
}

async function failSession(
  message: string,
  source: TunerWebSocket,
  version: number,
): Promise<void> {
  if (version !== lifecycleVersion || websocket !== source) return
  connectionError.value = message
  lifecycleVersion++
  await releaseResources()
  isConnected.value = false
  connecting.value = false
  tunerStore.reset()
}

// 断开WebSocket连接
const disconnectWebSocket = async () => {
  lifecycleVersion++
  await releaseResources()
  isConnected.value = false
  connecting.value = false
  tunerStore.reset()
}

// 组件卸载时清理
onUnmounted(() => {
  void disconnectWebSocket()
})

</script>

<style scoped>
.tuner-view {
  max-width: 800px;
  margin: 0 auto;
  padding: 20px;
}

.tuner-view h1 {
  margin-bottom: 30px;
  color: #2c3e50;
  font-size: 28px;
}

.tuner-view nav { margin-bottom: 20px; }
.tuner-view nav a { color: #0369a1; text-decoration: none; font-weight: 600; }

.connection-status {
  margin: 40px 0;
}

.tuning-settings {
  max-width: 480px;
  margin: 0 auto 24px;
  padding: 18px;
  text-align: left;
  background: rgba(44, 62, 80, 0.06);
  border-radius: 12px;
}

.tuning-settings h2 {
  margin: 0 0 8px;
  font-size: 18px;
}

.tuning-settings p {
  margin: 8px 0;
  color: #52606d;
}

.preset-selector,
.custom-targets label {
  display: flex;
  align-items: center;
  gap: 8px;
}

.preset-selector select,
.custom-targets select {
  min-width: 130px;
  padding: 6px 8px;
}

.custom-targets {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}

.active-targets {
  color: #2c3e50;
  font-weight: 600;
}

.error-message {
  color: #f56565;
  margin-top: 10px;
  font-size: 14px;
}

.tuner-content {
  display: flex;
  flex-direction: column;
  gap: 20px;
  align-items: center;
}

.tuner-display {
  display: flex;
  flex-direction: column;
  gap: 30px;
  width: 100%;
  align-items: center;
}

.silence-message {
  margin-top: 20px;
  width: 100%;
}
</style>
