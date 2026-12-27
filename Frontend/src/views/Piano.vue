<template>
  <main class="piano-view">
    <nav><RouterLink to="/">吉他调音</RouterLink> <span>｜</span> <RouterLink to="/piano">钢琴单音</RouterLink> <span>｜</span> <RouterLink to="/chord">和弦识别</RouterLink> <span>｜</span> <RouterLink to="/practice/piano">钢琴练习</RouterLink> <span>｜</span> <RouterLink to="/practice/guitar">吉他练习</RouterLink></nav>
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
import { RouterLink } from 'vue-router'
import { useLocalPiano } from '@/composables/useLocalPiano'
import type { PianoObservation } from '@/audio/piano/pianoStream'
import { isPianoSilenceResponse } from '@/types/piano'
import PianoKeyboard from '@/components/PianoKeyboard.vue'
import { usePianoStore } from '@/stores/piano'

const store = usePianoStore()

// 只有稳定结果更新主读数，短静音保留最近一次读数。
function showResult(data: PianoObservation): void {
  if (isPianoSilenceResponse(data)) store.markSilence(data.clear_display)
  else if (data.signal_state === 'unstable') store.markUnstable(data)
  else store.update(data)
}

const { connected, connecting, error, start, stop } = useLocalPiano(showResult, () => store.reset())
</script>

<style scoped>
.piano-view { max-width: 1100px; margin: 0 auto; padding: 20px; text-align: center; }
nav { margin-bottom: 24px; } nav a { color: #0369a1; text-decoration: none; font-weight: 600; }
.mode-boundary { color: #92400e; font-weight: 600; }
.reading { display: grid; gap: 8px; margin: 28px auto 8px; min-height: 100px; } .reading strong { font-size: 52px; } .reading span, .reading small { color: #475569; } .error { color: #dc2626; }
</style>
