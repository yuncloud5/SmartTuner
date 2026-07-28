<template>
  <div class="tuner-view">
    <h1>SmartTuner - 智能乐器调音器</h1>
    
    <div v-if="!isConnected" class="connection-status">
      <el-button type="primary" @click="connectWebSocket" :loading="connecting">
        {{ connecting ? '连接中...' : '开始调音' }}
      </el-button>
      <p v-if="connectionError" class="error-message">{{ connectionError }}</p>
    </div>
    
    <div v-else class="tuner-content">
      <el-button type="danger" @click="disconnectWebSocket">停止调音</el-button>
      
      <div class="tuner-display">
        <NoteDisplay />
        <PitchMeter :cents-error="tunerStore.cents_error" />
      </div>
      
      <div v-if="tunerStore.isSilence" class="silence-message">
        <el-alert type="info" :closable="false">
          {{ isCalibrating ? '正在校准环境噪声，请保持安静片刻…' : '未检测到稳定音频信号，请确保麦克风已启用并发出声音' }}
        </el-alert>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useTunerStore } from '@/stores/tuner'
import { TunerWebSocket } from '@/api/websocket'
import { MicrophoneCapture } from '@/audio/microphone'
import NoteDisplay from '@/components/NoteDisplay.vue'
import PitchMeter from '@/components/PitchMeter.vue'

const tunerStore = useTunerStore()
const isConnected = ref(false)
const connecting = ref(false)
const connectionError = ref<string | null>(null)
const isCalibrating = ref(false)

let websocket: TunerWebSocket | null = null
let microphone: MicrophoneCapture | null = null

// 连接WebSocket
const connectWebSocket = async () => {
  if (websocket && websocket.isConnected()) {
    return
  }
  
  connecting.value = true
  connectionError.value = null
  
  try {
    microphone = new MicrophoneCapture()
    const sampleRate = await microphone.start((audioFrame) => {
      websocket?.sendAudio(audioFrame)
    })
    websocket = new TunerWebSocket(`ws://localhost:8000/ws/tuner?sample_rate=${sampleRate}`)
    
    websocket.onOpen(() => {
      isConnected.value = true
      connecting.value = false
      isCalibrating.value = true
      console.log('WebSocket connected successfully')
    })
    
    websocket.onMessage((data) => {
      if ('silence' in data && data.silence) {
        isCalibrating.value = Boolean(data.calibrating)
        tunerStore.reset()
      } else {
        isCalibrating.value = false
        // TypeScript类型断言
        const result = data as any
        tunerStore.updateResult({
          frequency: result.frequency,
          note: result.note,
          target_note: result.target_note,
          target_frequency: result.target_frequency,
          cents_error: result.cents_error,
          status: result.status,
          string_index: result.string_index,
          midi_note: result.midi_note
        })
      }
    })
    
    websocket.onError((error) => {
      console.error('WebSocket error:', error)
      connectionError.value = '连接失败，请检查后端服务是否运行'
      isConnected.value = false
      connecting.value = false
    })
    
    websocket.onClose(() => {
      isConnected.value = false
      connecting.value = false
    })
    
    await websocket.connect()
  } catch (error) {
    console.error('Failed to connect WebSocket:', error)
    connectionError.value = error instanceof Error && error.message.includes('麦克风')
      ? error.message
      : '连接失败，请检查麦克风权限、网络和后端服务'
    isConnected.value = false
    connecting.value = false
    await microphone?.stop()
    microphone = null
  }
}

// 断开WebSocket连接
const disconnectWebSocket = async () => {
  if (websocket) {
    websocket.close()
    websocket = null
  }
  await microphone?.stop()
  microphone = null
  isConnected.value = false
  isCalibrating.value = false
  tunerStore.reset()
}

// 组件卸载时清理
onUnmounted(() => {
  void disconnectWebSocket()
})

// 页面加载时尝试自动连接（可选）
onMounted(() => {
  // 可以选择自动连接或等待用户点击
  // connectWebSocket()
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

.connection-status {
  margin: 40px 0;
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
