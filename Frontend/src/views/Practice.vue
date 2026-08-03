<template>
  <main class="practice-view">
    <nav>
      <RouterLink to="/">吉他调音</RouterLink><span>｜</span>
      <RouterLink to="/piano">钢琴单音</RouterLink><span>｜</span>
      <RouterLink to="/chord">和弦识别</RouterLink><span>｜</span>
      <RouterLink to="/practice">和弦练习</RouterLink>
    </nav>

    <h1>和弦练习</h1>
    <p class="privacy-boundary" role="note">识别仅实时发送到本地配置的服务；练习历史仅保存在此浏览器，不保存音频、PCM 或设备信息。</p>

    <section class="preset-panel" aria-labelledby="preset-title">
      <h2 id="preset-title">选择练习</h2>
      <label>
        预设
        <select :value="store.selectedPresetId" :disabled="presetSelectionDisabled" @change="selectPreset">
          <option v-for="preset in PRACTICE_PRESETS" :key="preset.id" :value="preset.id">
            {{ preset.name }}（{{ difficultyText(preset.difficulty) }}）
          </option>
        </select>
      </label>
      <ul class="preset-list">
        <li v-for="preset in PRACTICE_PRESETS" :key="preset.id" :data-preset-id="preset.id">
          <strong>{{ preset.name }}</strong> · {{ difficultyText(preset.difficulty) }} ·
          <span :data-target-sequence="preset.targets.join(',')">{{ preset.targets.map(chordSymbol).join(' → ') }}</span>
        </li>
      </ul>
    </section>

    <p v-if="store.storageWarning" data-testid="history-warning" class="warning" role="alert" aria-live="assertive">
      {{ store.storageWarning }}
    </p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <section class="practice-controls" aria-label="练习控制">
      <el-button
        v-if="connecting"
        data-testid="cancel-connecting"
        type="warning"
        @click="cancelConnecting"
      >取消连接</el-button>
      <el-button
        v-else-if="isFinalSettlement"
        data-testid="settling-practice"
        type="info"
        disabled
      >正在结算...</el-button>
      <el-button
        v-else-if="!connected"
        data-testid="start-practice"
        type="primary"
        @click="start"
      >
        {{ store.phase === 'exercise_completed' ? '再次练习' : '开始练习' }}
      </el-button>
      <el-button v-else data-testid="stop-practice" type="danger" @click="stop">停止练习</el-button>
      <el-button
        v-if="store.phase === 'recognizing'"
        data-testid="skip-chord"
        type="warning"
        @click="skip"
      >跳过当前和弦</el-button>
    </section>

    <section class="practice-status">
      <h2 aria-live="polite" aria-atomic="true">{{ phaseText }}</h2>
      <template v-if="store.session">
        <p v-if="store.phase === 'countdown'">倒计时：{{ countdownSeconds }} 秒</p>
        <p>目标 <span :data-target-label="store.currentTarget ?? ''">{{ chordSymbol(store.currentTarget) }}</span></p>
        <p>进度：{{ store.progress.current }}/{{ store.progress.total }}（已完成 {{ store.progress.completed }}）</p>
        <p>练习用时：{{ formattedDuration }}</p>
        <p>当前识别：{{ recognitionText }}</p>
        <p>信号状态：{{ signalStateText }}</p>
        <div v-if="store.phase === 'recognizing'" class="hold-progress">
          <p>稳定窗口：{{ store.session.correctHitCount }}/{{ PRACTICE_TIMING.requiredStableHits }} · 保持 {{ holdProgressMs }}/{{ PRACTICE_TIMING.requiredHoldMs }} ms</p>
          <progress
            :value="holdProgressMs"
            :max="PRACTICE_TIMING.requiredHoldMs"
            :aria-valuenow="holdProgressMs"
            :aria-valuemin="0"
            :aria-valuemax="PRACTICE_TIMING.requiredHoldMs"
            aria-label="目标和弦稳定保持进度"
          />
        </div>
        <p v-if="store.phase === 'current_chord_completed'" class="feedback" aria-live="polite" aria-atomic="true">{{ currentFeedback }}</p>
      </template>
      <p v-else>待开始</p>
    </section>

    <section v-if="completedSession && store.metrics" class="result-panel" aria-labelledby="result-title">
      <h2 id="result-title">练习结束</h2>
      <dl class="metrics">
        <div><dt>完成率</dt><dd>{{ store.metrics.completionRate.toFixed(1) }}%</dd></div>
        <div><dt>准确率</dt><dd>{{ store.metrics.accuracyRate.toFixed(1) }}%</dd></div>
        <div><dt>得分</dt><dd>{{ store.metrics.score }}</dd></div>
        <div><dt>总耗时</dt><dd>{{ formatDuration(store.metrics.totalDurationMs) }}</dd></div>
        <div><dt>错误数</dt><dd>{{ store.metrics.totalErrors }}</dd></div>
      </dl>
      <h3>逐和弦明细</h3>
      <table>
        <thead><tr><th>目标</th><th>状态</th><th>用时</th><th>错误</th></tr></thead>
        <tbody>
          <tr v-for="attempt in completedSession.attempts" :key="attempt.targetIndex">
            <td :data-target-label="attempt.targetLabel">{{ chordSymbol(attempt.targetLabel) }}</td>
            <td>{{ attemptStatusText(attempt.status) }}</td>
            <td>{{ formatDuration(attempt.durationMs ?? 0) }}</td>
            <td>{{ attempt.errorCount }}</td>
          </tr>
        </tbody>
      </table>
      <h3>建议</h3>
      <ul><li v-for="suggestion in store.suggestions" :key="suggestion.code">{{ suggestion.message }}</li></ul>
    </section>

    <section class="history-panel" aria-labelledby="history-title">
      <div class="history-title"><h2 id="history-title">最近练习</h2><el-button data-testid="clear-history" :disabled="!store.hasStoredValue" @click="store.clearHistory">清空历史</el-button></div>
      <p v-if="store.historyRecords.length === 0">暂无已完成练习。</p>
      <table v-else>
        <thead><tr><th>预设</th><th>完成率</th><th>准确率</th><th>得分</th><th>总耗时</th></tr></thead>
        <tbody>
          <tr v-for="record in store.historyRecords" :key="record.id">
            <td>{{ record.preset.name }}</td>
            <td>{{ record.metrics.completionRate.toFixed(1) }}%</td>
            <td>{{ record.metrics.accuracyRate.toFixed(1) }}%</td>
            <td>{{ record.metrics.score }}</td>
            <td>{{ formatDuration(record.metrics.totalDurationMs) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ChordWebSocket } from '@/api/chord_websocket'
import { MicrophoneCapture } from '@/audio/microphone'
import { buildBackendWebSocketUrl } from '@/config/backend'
import { PRACTICE_PRESETS } from '@/practice/presets'
import { PRACTICE_TIMING } from '@/practice/session'
import { usePracticeStore } from '@/stores/practice'
import type { PracticePreset, PracticeTargetStatus } from '@/practice/types'

const store = usePracticeStore()
const connected = ref(false)
const connecting = ref(false)
const error = ref<string | null>(null)
let microphone: MicrophoneCapture | null = null
let websocket: ChordWebSocket | null = null
let tickTimer: ReturnType<typeof setInterval> | null = null
let lifecycleVersion = 0

const presetSelectionDisabled = computed(() => connecting.value || (store.session !== null && store.phase !== 'exercise_completed'))
const isFinalSettlement = computed(() => (
  store.session?.finishedAtMs !== null && store.phase === 'current_chord_completed'
))
const phaseText = computed(() => ({
  idle: '待开始',
  countdown: '倒计时',
  recognizing: '识别中',
  current_chord_completed: '当前和弦完成',
  exercise_completed: '练习结束',
}[store.phase]))
const countdownSeconds = computed(() => {
  const session = store.session
  if (!session) return 0
  return Math.max(0, Math.ceil((PRACTICE_TIMING.countdownMs - (session.lastUpdatedAtMs - session.createdAtMs)) / 1_000))
})
const recognitionText = computed(() => chordSymbol(store.session?.currentRecognition?.label ?? null))
const signalStateText = computed(() => ({ stable: '稳定', unstable: '不稳定', silence: '静音' }[store.session?.currentRecognition?.signalState ?? 'silence']))
const holdProgressMs = computed(() => {
  const session = store.session
  if (!session || session.correctHoldStartedAtMs === null) return 0
  return Math.min(PRACTICE_TIMING.requiredHoldMs, Math.max(0, session.lastUpdatedAtMs - session.correctHoldStartedAtMs))
})
const formattedDuration = computed(() => {
  const session = store.session
  if (!session) return formatDuration(0)
  if (session.finishedAtMs !== null) return formatDuration(session.totalDurationMs)
  if (store.metrics) return formatDuration(store.metrics.totalDurationMs)
  const startedAt = session.recognizingStartedAtMs
  return formatDuration(startedAt === null ? 0 : Math.max(0, session.lastUpdatedAtMs - startedAt))
})
const currentFeedback = computed(() => {
  const session = store.session
  const attempt = session?.attempts[session.currentTargetIndex]
  if (!attempt) return ''
  if (session.finishedAtMs !== null) return '练习已完成，正在生成结果。'
  return attempt.status === 'timed_out' ? '当前和弦超时，准备下一目标。'
    : attempt.status === 'skipped' ? '已跳过当前和弦，准备下一目标。'
      : '目标已完成，准备下一目标。'
})
const completedSession = computed(() => store.phase === 'exercise_completed' ? store.session : null)

function chordSymbol(label: string | null | undefined): string {
  if (!label) return '未识别'
  const [root, quality] = label.split('_')
  return quality === 'minor' ? `${root}m` : root
}
function difficultyText(difficulty: PracticePreset['difficulty']): string { return difficulty === 'advanced' ? '进阶' : '入门' }
function attemptStatusText(status: PracticeTargetStatus): string {
  return ({ pending: '待开始', active: '进行中', success: '完成', timed_out: '超时', skipped: '已跳过' }[status])
}
function formatDuration(durationMs: number): string {
  const totalSeconds = Math.max(0, Math.floor(durationMs / 1_000))
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, '0')}`
}
function selectPreset(event: Event): void { store.selectPreset((event.target as HTMLSelectElement).value) }

function clearTickTimer(): void {
  if (tickTimer !== null) clearInterval(tickTimer)
  tickTimer = null
}
function tick(version: number): void {
  if (version !== lifecycleVersion) return
  store.tick()
  handlePracticeUpdate()
}
function handlePracticeUpdate(): void {
  if (store.phase === 'exercise_completed') void releaseAllResources()
  else if (store.session?.finishedAtMs !== null) void releaseAudioResources()
}
function beginTickTimer(version: number): void {
  clearTickTimer()
  tickTimer = setInterval(() => tick(version), 100)
}

async function releaseAudioResources(): Promise<void> {
  // Detach ownership before close: an explicit close must not recursively enter remote-close handling.
  const currentWebSocket = websocket
  const currentMicrophone = microphone
  websocket = null
  microphone = null
  connected.value = false
  connecting.value = false
  currentWebSocket?.close()
  await currentMicrophone?.stop()
}
async function releaseAllResources(): Promise<void> {
  clearTickTimer()
  await releaseAudioResources()
}
function stopStoreIfActive(): void {
  if (store.session !== null && store.phase !== 'exercise_completed') store.stop()
}
async function failSession(message: string, source?: ChordWebSocket): Promise<void> {
  if (source && websocket !== source) return
  error.value = message
  lifecycleVersion += 1
  // Stop synchronously before awaiting device shutdown; preserve a prior completed result during retry failure.
  stopStoreIfActive()
  await releaseAllResources()
}

async function start(): Promise<void> {
  if (connecting.value || connected.value || microphone !== null || websocket !== null) return
  const version = ++lifecycleVersion
  connecting.value = true
  error.value = null
  try {
    // Validate deterministic configuration before privacy-sensitive microphone permission.
    const websocketUrl = new URL(buildBackendWebSocketUrl('/ws/chord'))
    const currentMicrophone = new MicrophoneCapture()
    let currentWebSocket: ChordWebSocket | null = null
    microphone = currentMicrophone
    const sampleRate = await currentMicrophone.start((frame) => {
      if (version === lifecycleVersion && microphone === currentMicrophone) currentWebSocket?.sendAudio(frame)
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
      if ('error' in data) { void failSession(data.error, currentWebSocket); return }
      store.applyRecognition({ recognized: data.recognized, signalState: data.signal_state, label: data.recognized ? data.label : null })
      handlePracticeUpdate()
    })
    currentWebSocket.onError(() => { void failSession('和弦练习连接异常，请检查后端服务后重试', currentWebSocket) })
    currentWebSocket.onClose(() => { void failSession('和弦练习连接已意外断开，请重新开始练习', currentWebSocket) })
    await currentWebSocket.connect()
    if (version !== lifecycleVersion || websocket !== currentWebSocket) return
    // Countdown starts only after both microphone and websocket are ready.
    store.start()
    connected.value = true
    beginTickTimer(version)
  } catch (cause) {
    if (version === lifecycleVersion) {
      const message = cause instanceof Error ? cause.message : '无法启动和弦练习'
      await failSession(message)
    }
  } finally {
    if (version === lifecycleVersion) connecting.value = false
  }
}
async function stop(): Promise<void> {
  lifecycleVersion += 1
  clearTickTimer()
  stopStoreIfActive()
  await releaseAudioResources()
}
async function cancelConnecting(): Promise<void> {
  if (!connecting.value) return
  lifecycleVersion += 1
  error.value = null
  // store.start() has not happened yet; preserve any older completed result during a cancelled retry.
  await releaseAudioResources()
}
function skip(): void {
  store.skip()
  handlePracticeUpdate()
}

onMounted(() => store.loadHistory())
onUnmounted(() => {
  lifecycleVersion += 1
  clearTickTimer()
  // Unmount has no visible result to preserve; a final settlement is already idempotently persisted by stop().
  if (store.session !== null) store.stop()
  void releaseAudioResources()
})
</script>

<style scoped>
.practice-view { max-width: 960px; margin: 0 auto; padding: 20px; text-align: center; }
nav { margin-bottom: 24px; } nav a { color: #0369a1; text-decoration: none; font-weight: 600; }
.privacy-boundary { color: #475569; }
.preset-panel, .practice-status, .result-panel, .history-panel { margin: 20px auto; padding: 18px; text-align: left; background: rgb(255 255 255 / 65%); border-radius: 12px; }
.preset-panel label, .practice-controls, .history-title { display: flex; align-items: center; gap: 10px; }
.preset-list { margin-bottom: 0; } .preset-list li { margin: 7px 0; }
.practice-controls { justify-content: center; margin: 20px 0; }.practice-status { text-align: center; }
.hold-progress progress { width: min(360px, 100%); }.feedback { color: #0369a1; font-weight: 600; }
.metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 12px; }.metrics div { padding: 10px; background: #f8fafc; }.metrics dt { color: #475569; }.metrics dd { margin: 4px 0 0; font-weight: 700; }
.history-title { justify-content: space-between; } table { width: 100%; border-collapse: collapse; } th, td { padding: 8px; border-bottom: 1px solid #cbd5e1; text-align: left; }
.error { color: #b91c1c; }.warning { color: #92400e; background: #fef3c7; padding: 10px; border-radius: 8px; }
</style>
