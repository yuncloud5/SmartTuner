<template>
  <div class="tuner-view">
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
      <p :class="['input-level', { waiting: !hasAudioFrames }]">{{ inputLevelText }}</p>
      <p v-if="backendDiagnostic" class="backend-diagnostic">{{ backendDiagnostic }}</p>
      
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
import { computed, ref, watch, onUnmounted } from 'vue'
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
const hasAudioFrames = ref(false)
const inputRms = ref(0)
const backendDiagnostic = ref('')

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
const inputLevelText = computed(() => (
  hasAudioFrames.value
    ? `当前输入电平：${inputRms.value.toFixed(4)} RMS`
    : '正在等待浏览器音频帧…'
))

let websocket: TunerWebSocket | null = null
let microphone: MicrophoneCapture | null = null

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
    // 忽略损坏的本地设置，安全地回退到标准调弦。
  }
  return [...tuningPresets.standard]
}

function persistCustomTuning(): void {
  try {
    localStorage.setItem(customTuningStorageKey, JSON.stringify(customTargetNotes.value))
  } catch {
    // 存储不可用时仍保留本次页面会话中的配置，不影响调音。
  }
}

watch(selectedPreset, (preset) => {
  if (preset === 'custom') {
    persistCustomTuning()
  }
})

// 连接WebSocket
const connectWebSocket = async () => {
  if (websocket && websocket.isConnected()) {
    return
  }
  
  connecting.value = true
  connectionError.value = null
  hasAudioFrames.value = false
  inputRms.value = 0
  backendDiagnostic.value = '正在等待后端校准反馈…'
  
  try {
    microphone = new MicrophoneCapture()
    const sampleRate = await microphone.start((audioFrame) => {
      let sumOfSquares = 0
      for (const sample of audioFrame) {
        sumOfSquares += sample * sample
      }
      inputRms.value = Math.sqrt(sumOfSquares / audioFrame.length)
      hasAudioFrames.value = true
      websocket?.sendAudio(audioFrame)
    })
    const query = new URLSearchParams({ sample_rate: String(sampleRate) })
    // 标准吉他保持既有协议与后端默认路径；仅非标准配置传递目标音符。
    if (selectedPreset.value !== 'standard') {
      query.set('target_notes', JSON.stringify(activeTargetNotes.value))
    }
    websocket = new TunerWebSocket(`ws://localhost:8000/ws/tuner?${query.toString()}`)
    
    websocket.onOpen(() => {
      isConnected.value = true
      connecting.value = false
      isCalibrating.value = true
      console.log('WebSocket connected successfully')
    })
    
    websocket.onMessage((data) => {
      if ('error' in data) {
        connectionError.value = data.error
        backendDiagnostic.value = data.error
        void disconnectWebSocket()
        return
      }
      if ('silence' in data) {
        isCalibrating.value = Boolean(data.calibrating)
        backendDiagnostic.value = formatBackendDiagnostic(
          data.reason,
          data.input_rms,
          data.gate_threshold,
          data.pitch_diagnostic
        )
        tunerStore.reset()
        return
      }

      isCalibrating.value = false
      backendDiagnostic.value = `已识别稳定音高：${data.frequency.toFixed(1)} Hz`
      tunerStore.updateResult({
        frequency: data.frequency,
        note: data.note,
        target_note: data.target_note,
        target_frequency: data.target_frequency,
        cents_error: data.cents_error,
        status: data.status,
        string_index: data.string_index,
        midi_note: data.midi_note
      })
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
  hasAudioFrames.value = false
  inputRms.value = 0
  backendDiagnostic.value = ''
  tunerStore.reset()
}

// 组件卸载时清理
onUnmounted(() => {
  void disconnectWebSocket()
})

function formatBackendDiagnostic(
  reason?: 'calibrating' | 'below_gate' | 'no_stable_pitch',
  backendRms?: number,
  threshold?: number,
  pitchDiagnostic?: string | null
): string {
  const details = backendRms !== undefined && threshold !== undefined
    ? `（后端 RMS ${backendRms.toFixed(4)}，门限 ${threshold.toFixed(4)}）`
    : ''
  if (reason === 'calibrating') return `正在校准环境噪声${details}`
  if (reason === 'below_gate') return `声音低于有效门限${details}`
  if (reason === 'no_stable_pitch') {
    const diagnostic = pitchDiagnostic ? `：${pitchDiagnostic}` : ''
    return `后端已收到声音，但未提取到稳定单音${diagnostic}${details}`
  }
  return '未检测到稳定音频信号'
}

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

.input-level {
  margin: 0;
  color: #276749;
  font-size: 14px;
}

.input-level.waiting {
  color: #b7791f;
}

.backend-diagnostic {
  max-width: 460px;
  margin: 0;
  color: #52606d;
  font-size: 14px;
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
