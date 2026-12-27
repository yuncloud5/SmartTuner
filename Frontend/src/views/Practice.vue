<template>
  <main class="practice-view">
    <nav>
      <RouterLink to="/">吉他调音</RouterLink><span>｜</span>
      <RouterLink to="/piano">钢琴单音</RouterLink><span>｜</span>
      <RouterLink to="/chord">和弦识别</RouterLink><span>｜</span>
      <RouterLink to="/practice/piano">钢琴练习</RouterLink><span>｜</span>
      <RouterLink to="/practice/guitar">吉他练习</RouterLink>
    </nav>

    <h1>吉他和弦练习</h1>
    <p class="privacy-boundary" role="note">音频在浏览器本地识别；练习历史仅保存在此浏览器，不保存音频、PCM 或设备信息。</p>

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
      >取消启动</el-button>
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
import { computed, onMounted, onUnmounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useLocalGuitar } from '@/composables/useLocalGuitar'
import { PRACTICE_PRESETS } from '@/practice/presets'
import { PRACTICE_TIMING } from '@/practice/session'
import { usePracticeStore } from '@/stores/practice'
import type { PracticePreset, PracticeTargetStatus } from '@/practice/types'

const store = usePracticeStore()
let tickTimer: ReturnType<typeof setInterval> | null = null
const { connected, connecting, error, start: startAudio, stop: stopAudio } = useLocalGuitar('chord', data => {
  store.applyRecognition({ recognized: data.recognized, signalState: data.signal_state, label: data.recognized ? data.label : null })
  handlePracticeUpdate()
}, () => {
  // 异常或退出时清除尚未完成的练习，已结算的结果继续显示。
  if (store.session && store.session.finishedAtMs === null) {
    clearTickTimer()
    store.stop()
  }
})

const presetSelectionDisabled = computed(() => connecting.value || (store.session !== null && store.phase !== 'exercise_completed'))
const isFinalSettlement = computed(() => store.session?.finishedAtMs != null && store.phase === 'current_chord_completed')
const phaseText = computed(() => ({
  idle: '待开始', countdown: '倒计时', recognizing: '识别中',
  current_chord_completed: '当前和弦完成', exercise_completed: '练习结束',
}[store.phase]))
const countdownSeconds = computed(() => {
  const session = store.session
  if (!session) return 0
  return Math.max(0, Math.ceil((PRACTICE_TIMING.countdownMs - (session.lastUpdatedAtMs - session.createdAtMs)) / 1000))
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
    : attempt.status === 'skipped' ? '已跳过当前和弦，准备下一目标。' : '目标已完成，准备下一目标。'
})
const completedSession = computed(() => store.phase === 'exercise_completed' ? store.session : null)

function chordSymbol(label: string | null | undefined): string {
  if (!label) return '未识别'
  const [root, quality] = label.split('_')
  return quality === 'minor' ? root + 'm' : root
}
function difficultyText(difficulty: PracticePreset['difficulty']): string { return difficulty === 'advanced' ? '进阶' : '入门' }
function attemptStatusText(status: PracticeTargetStatus): string {
  return ({ pending: '待开始', active: '进行中', success: '完成', timed_out: '超时', skipped: '已跳过' }[status])
}
function formatDuration(durationMs: number): string {
  const seconds = Math.max(0, Math.floor(durationMs / 1000))
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
}
function selectPreset(event: Event): void { store.selectPreset((event.target as HTMLSelectElement).value) }
function clearTickTimer(): void {
  if (tickTimer !== null) clearInterval(tickTimer)
  tickTimer = null
}
function handlePracticeUpdate(): void {
  if (store.phase === 'exercise_completed') {
    clearTickTimer()
    void stopAudio()
  } else if (store.session && store.session.finishedAtMs !== null && connected.value) {
    // 最后一个目标结算后释放麦克风，计时器继续完成反馈阶段。
    void stopAudio()
  }
}
async function start(): Promise<void> {
  if (connecting.value || connected.value) return
  if (!await startAudio()) return
  store.start()
  clearTickTimer()
  tickTimer = setInterval(() => { store.tick(); handlePracticeUpdate() }, 100)
}
async function stop(): Promise<void> {
  clearTickTimer()
  store.stop()
  await stopAudio()
}
function cancelConnecting(): void { void stopAudio() }
function skip(): void { store.skip(); handlePracticeUpdate() }

onMounted(() => store.loadHistory())
onUnmounted(() => {
  clearTickTimer()
  if (store.session !== null) store.stop()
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
