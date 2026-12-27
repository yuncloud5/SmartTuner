<template>
  <div class="tuner-view">
    <nav><RouterLink to="/">吉他调音</RouterLink> <span>｜</span> <RouterLink to="/piano">钢琴单音</RouterLink> <span>｜</span> <RouterLink to="/chord">和弦识别</RouterLink> <span>｜</span> <RouterLink to="/practice/piano">钢琴练习</RouterLink> <span>｜</span> <RouterLink to="/practice/guitar">吉他练习</RouterLink></nav>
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
      <el-button type="primary" @click="startTuning" :loading="connecting">
        {{ connecting ? '启动中...' : '开始调音' }}
      </el-button>
      <p v-if="connectionError" class="error-message">{{ connectionError }}</p>
    </div>
    
    <div v-else class="tuner-content">
      <el-button type="danger" @click="disconnectTuning">停止调音</el-button>
      <p class="active-targets">本次目标（1→6）：{{ activeTargetNotes.join(' · ') }}</p>
      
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
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useTunerStore } from '@/stores/tuner'
import { useLocalGuitar } from '@/composables/useLocalGuitar'
import { isSilenceResponse } from '@/types/tuner'
import type { LocalTuningResult } from '@/audio/local/guitarTuner'
import NoteDisplay from '@/components/NoteDisplay.vue'
import PitchMeter from '@/components/PitchMeter.vue'

const tunerStore = useTunerStore()
type TuningPreset = 'standard' | 'drop_d' | 'open_g' | 'custom'
const tuningPresets: Record<Exclude<TuningPreset, 'custom'>, string[]> = {
  standard: ['E4', 'B3', 'G3', 'D3', 'A2', 'E2'],
  drop_d: ['E4', 'B3', 'G3', 'D3', 'A2', 'D2'],
  open_g: ['D4', 'B3', 'G3', 'D3', 'G2', 'D2'],
}
const customTuningStorageKey = 'smarttuner.custom-target-notes'
const noteOptions = [1, 2, 3, 4, 5].flatMap(octave =>
  ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'].map(pc => pc + octave))
const selectedPreset = ref<TuningPreset>('standard')
const customTargetNotes = ref<string[]>(loadCustomTargetNotes())
const activeTargetNotes = computed(() =>
  selectedPreset.value === 'custom' ? customTargetNotes.value : tuningPresets[selectedPreset.value])

function loadCustomTargetNotes(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(customTuningStorageKey) ?? 'null')
    if (Array.isArray(saved) && saved.length === 6 && saved.every(n => typeof n === 'string' && noteOptions.includes(n))) return saved
  } catch { /* 存储不可用时使用标准调弦。 */ }
  return [...tuningPresets.standard]
}
function persistCustomTuning(): void {
  try { localStorage.setItem(customTuningStorageKey, JSON.stringify(customTargetNotes.value)) } catch { /* 保留当前会话配置。 */ }
}
watch(selectedPreset, preset => { if (preset === 'custom') persistCustomTuning() })

function applyResult(result: LocalTuningResult): void {
  if (isSilenceResponse(result)) tunerStore.handleSilence(result.clear_display)
  else if (result.signal_state === 'unstable') tunerStore.markUnstable(result)
  else tunerStore.updateResult(result)
}
const { connected: isConnected, connecting, error: connectionError, start, stop: disconnectTuning } =
  useLocalGuitar('tuner', applyResult, () => tunerStore.reset())

async function startTuning(): Promise<void> {
  // 将本轮目标快照传给 Worker，避免识别期间配置变化。
  await start([...activeTargetNotes.value])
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
