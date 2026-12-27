<template>
  <main class="piano-practice-view">
    <nav class="top-nav" aria-label="主导航">
      <span class="brand">SmartTuner</span>
      <div class="nav-links">
        <RouterLink to="/">吉他调音</RouterLink>
        <RouterLink to="/piano">钢琴单音</RouterLink>
        <RouterLink to="/chord">和弦识别</RouterLink>
        <RouterLink to="/practice/piano" aria-current="page">钢琴练习</RouterLink>
        <RouterLink to="/practice/guitar">吉他练习</RouterLink>
      </div>
    </nav>

    <header class="page-head">
      <h1>钢琴练习</h1>
      <p>选择练习内容，按顺序弹奏高亮琴键。音高在浏览器本地识别。</p>
    </header>

    <div class="workspace">
      <!-- 左侧：键盘 + 摄像头视觉区 -->
      <section class="visual-col" aria-label="练习与视觉区域">
        <div class="card keyboard-card">
          <div class="card-head">
            <span class="card-title">钢琴键盘</span>
            <span class="hint-dot">蓝色琴键为当前练习目标</span>
          </div>
          <PianoKeyboard
            :active-midi="targetMidi"
            :detected-midi="detected?.midi_note"
            :min-midi="60"
            :max-midi="72"
          />
        </div>

        <CameraPreview ref="cameraRef" />
      </section>

      <!-- 右侧：练习控制与反馈区 -->
      <section class="control-col" aria-label="练习控制与反馈区域">
        <div class="card">
          <div class="card-head"><span class="card-title">练习设置</span></div>
          <label class="field">
            <span class="field-label">练习内容</span>
            <select v-model="presetId" :disabled="connected || connecting" @change="resetSelection">
              <option v-for="preset in PIANO_PRACTICE_PRESETS" :key="preset.id" :value="preset.id">
                {{ preset.name }}
              </option>
            </select>
          </label>
          <p class="target-sequence">
            <span class="field-label">目标音符</span>
            {{ selectedPreset.targets.map(pianoNoteName).join(' → ') }}
          </p>

          <div class="actions">
            <button
              v-if="!connected"
              type="button"
              class="btn btn-primary"
              :disabled="connecting"
              @click="begin"
            >
              {{ connecting ? '正在申请麦克风…' : '开始练习' }}
            </button>
            <button v-else type="button" class="btn btn-outline" @click="stop">结束练习</button>
          </div>

          <p v-if="error" role="alert" class="error">{{ error }}</p>
        </div>

        <div class="card feedback-card" aria-live="polite">
          <div class="card-head"><span class="card-title">实时反馈</span></div>

          <div class="current-target">
            <span class="field-label">当前目标</span>
            <span class="target-note">{{ targetMidi === undefined ? '—' : pianoNoteName(targetMidi) }}</span>
          </div>

          <div class="detected-row">
            <span class="field-label">识别音符</span>
            <strong class="detected-note">{{ detected?.note ?? '—' }}</strong>
            <span v-if="detected" class="detected-meta">
              {{ detected.frequency.toFixed(1) }} Hz · {{ detected.cents_error.toFixed(1) }} 音分
            </span>
          </div>

          <div class="progress-row">
            <div class="progress-bar" role="progressbar" :aria-valuenow="progress" aria-valuemin="0" aria-valuemax="100">
              <div class="progress-fill" :style="{ width: progress + '%' }"></div>
            </div>
            <span class="progress-text">{{ session?.index ?? 0 }} / {{ selectedPreset.targets.length }}</span>
          </div>

          <p class="feedback" :data-state="feedbackState">{{ feedbackText }}</p>

          <div class="status-row">
            <span class="status-chip" :class="connected ? 'on' : 'off'">
              <span class="dot"></span>麦克风{{ connected ? '已开启' : '未开启' }}
            </span>
            <span class="status-chip" :class="cameraOn ? 'on' : 'off'">
              <span class="dot"></span>摄像头{{ cameraOn ? '已开启' : '未开启' }}
            </span>
          </div>
        </div>

        <div v-if="session && session.phase !== 'active'" class="card">
          <div class="card-head"><span class="card-title">本轮结果</span></div>
          <p class="result-line">完成 <strong>{{ session.index }}</strong> / {{ session.targets.length }} 个目标</p>
          <p class="result-line">错误次数 {{ session.errors }} · 用时 {{ elapsedSeconds }} 秒</p>
        </div>
      </section>
    </div>
  </main>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import CameraPreview from '@/components/CameraPreview.vue'
import PianoKeyboard from '@/components/PianoKeyboard.vue'
import { useLocalPiano } from '@/composables/useLocalPiano'
import type { PianoNoteResponse } from '@/types/piano'
import {
  createPianoSession, observePianoSession, stopPianoSession, pianoNoteName,
  PIANO_PRACTICE_PRESETS, type PianoPracticeSession,
} from '@/practice/pianoSession'

const presetId = ref<string>(PIANO_PRACTICE_PRESETS[0].id)
const selectedPreset = computed(() => (
  PIANO_PRACTICE_PRESETS.find(preset => preset.id === presetId.value) ?? PIANO_PRACTICE_PRESETS[0]
))
const session = ref<PianoPracticeSession | null>(null)
const detected = ref<PianoNoteResponse | null>(null)
const targetMidi = computed(() => {
  if (!session.value) return selectedPreset.value.targets[0]
  return session.value.phase === 'active' ? session.value.targets[session.value.index] : undefined
})
const elapsedSeconds = computed(() => {
  const current = session.value
  return current?.finishedAt == null ? '0.0' : ((current.finishedAt - current.startedAt) / 1000).toFixed(1)
})
const progress = computed(() => {
  const total = selectedPreset.value.targets.length
  if (!total) return 0
  return Math.min(100, Math.round(((session.value?.index ?? 0) / total) * 100))
})
const feedbackState = computed(() => {
  const feedback = session.value?.feedback
  if (feedback === 'correct' || feedback === 'complete') return 'good'
  if (feedback === 'incorrect') return 'bad'
  if (feedback === 'repeat') return 'warn'
  return 'idle'
})
const feedbackText = computed(() => {
  const feedback = session.value?.feedback
  if (!feedback || feedback === 'ready') return '开始练习后，请弹奏目标单音。'
  if (feedback === 'correct') return '正确，请弹奏下一个目标。'
  if (feedback === 'repeat') return '请松开琴键，再弹一次同一个音。'
  if (feedback === 'incorrect') return '音符不匹配，请重试当前目标。'
  if (feedback === 'complete') return '练习完成。'
  return '练习已结束。'
})

const { connected, connecting, error, start, stop } = useLocalPiano((result) => {
  if (result.silence) {
    if (result.clear_display) detected.value = null
  } else if (result.signal_state === 'stable') {
    detected.value = result
  }
  if (!session.value || session.value.phase !== 'active') return
  session.value = observePianoSession(session.value, result, performance.now())
  // 完成后立即释放麦克风，保留本轮统计供页面展示。
  if (session.value.phase === 'complete') void stop()
}, () => {
  if (session.value?.phase === 'active') {
    session.value = stopPianoSession(session.value, performance.now())
  }
})

// 通过子组件 ref 读取摄像头状态，避免重复实例化 useCamera 导致状态分离。
const cameraRef = ref<InstanceType<typeof CameraPreview> | null>(null)
const cameraOn = computed(() => !!cameraRef.value?.cameraOn)

async function begin(): Promise<void> {
  if (connecting.value || connected.value) return
  detected.value = null
  if (await start()) {
    session.value = createPianoSession(selectedPreset.value.targets, performance.now())
  }
}

function resetSelection(): void {
  session.value = null
  detected.value = null
}
</script>

<style scoped>
.piano-practice-view {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px 40px;
  color: #334155;
  text-align: left;
}

/* 顶部导航 */
.top-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 0;
  border-bottom: 1px solid #e2e8f0;
  margin-bottom: 20px;
}
.brand {
  font-size: 18px;
  font-weight: 700;
  color: #0369a1;
  letter-spacing: .5px;
}
.nav-links {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}
.nav-links a {
  padding: 8px 14px;
  border-radius: 8px;
  color: #64748b;
  text-decoration: none;
  font-weight: 500;
  font-size: 14px;
  transition: background .15s, color .15s;
}
.nav-links a:hover {
  background: #e0f2fe;
  color: #0369a1;
}
.nav-links a[aria-current="page"] {
  background: #e0f2fe;
  color: #0369a1;
  font-weight: 600;
}

/* 页面标题 */
.page-head { margin-bottom: 20px; }
.page-head h1 { margin: 0 0 4px; font-size: 26px; color: #0f172a; }
.page-head p { margin: 0; color: #64748b; font-size: 14px; }

/* 双栏工作区 */
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 7fr) minmax(0, 3fr);
  gap: 20px;
  align-items: start;
}
.visual-col { display: flex; flex-direction: column; gap: 20px; min-width: 0; }
.control-col { display: flex; flex-direction: column; gap: 20px; min-width: 0; }

/* 卡片 */
.card {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 20px;
}
.card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.card-title { font-size: 15px; font-weight: 600; color: #0f172a; }
.hint-dot { font-size: 12px; color: #0369a1; }

/* 字段 */
.field { display: flex; flex-direction: column; gap: 8px; margin-bottom: 16px; }
.field-label {
  font-size: 13px;
  color: #64748b;
  font-weight: 500;
}
select {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  color: #334155;
  font-size: 14px;
  cursor: pointer;
}
select:disabled { background: #f1f5f9; cursor: not-allowed; }
select:focus-visible { outline: 2px solid #0369a1; outline-offset: 1px; }

.target-sequence { margin: 0 0 16px; font-size: 14px; color: #334155; line-height: 1.6; }
.target-sequence .field-label { display: block; margin-bottom: 4px; }

/* 按钮 */
.actions { display: flex; gap: 10px; flex-wrap: wrap; }
.btn {
  padding: 10px 18px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background .15s, border-color .15s, opacity .15s;
}
.btn-primary { background: #0369a1; color: #fff; }
.btn-primary:hover:not(:disabled) { background: #075985; }
.btn-primary:disabled { opacity: .6; cursor: wait; }
.btn-outline { background: #fff; color: #0369a1; border-color: #cbd5e1; }
.btn-outline:hover { background: #f0f9ff; border-color: #0369a1; }
.btn:focus-visible { outline: 2px solid #0369a1; outline-offset: 2px; }

.error { margin: 12px 0 0; color: #b91c1c; font-size: 13px; }

/* 反馈卡片 */
.current-target { margin-bottom: 16px; }
.current-target .field-label { display: block; margin-bottom: 6px; }
.target-note {
  display: block;
  font-size: 44px;
  font-weight: 700;
  color: #0369a1;
  line-height: 1;
}
.detected-row { margin-bottom: 16px; }
.detected-row .field-label { display: block; margin-bottom: 6px; }
.detected-note { font-size: 20px; color: #0f172a; }
.detected-meta { display: block; margin-top: 4px; font-size: 12px; color: #64748b; }

/* 进度条 */
.progress-row { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.progress-bar {
  flex: 1;
  height: 8px;
  background: #e2e8f0;
  border-radius: 999px;
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  background: #0369a1;
  border-radius: 999px;
  transition: width .25s ease;
}
.progress-text { font-size: 13px; color: #64748b; white-space: nowrap; }

/* 反馈文字 */
.feedback {
  margin: 0 0 16px;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 13px;
  background: #f1f5f9;
  color: #475569;
}
.feedback[data-state="good"] { background: #ecfdf5; color: #047857; }
.feedback[data-state="bad"] { background: #fef2f2; color: #b91c1c; }
.feedback[data-state="warn"] { background: #fffbeb; color: #b45309; }

/* 状态徽标 */
.status-row { display: flex; gap: 8px; flex-wrap: wrap; }
.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: #f1f5f9;
  color: #64748b;
}
.status-chip .dot { width: 8px; height: 8px; border-radius: 50%; background: #94a3b8; }
.status-chip.on { background: #e0f2fe; color: #0369a1; }
.status-chip.on .dot { background: #0ea5e9; }

.result-line { margin: 4px 0; font-size: 14px; color: #334155; }

/* 响应式 */
@media (max-width: 900px) {
  .workspace { grid-template-columns: 1fr; }
  .top-nav { flex-direction: column; align-items: flex-start; gap: 12px; }
}
@media (max-width: 560px) {
  .piano-practice-view { padding: 0 16px 32px; }
  .nav-links a { padding: 8px 10px; font-size: 13px; }
}
</style>
