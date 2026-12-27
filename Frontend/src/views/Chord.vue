<template>
  <main class="chord-view">
    <nav>
      <RouterLink to="/">吉他调音</RouterLink><span>｜</span>
      <RouterLink to="/piano">钢琴单音</RouterLink><span>｜</span>
      <RouterLink to="/chord">和弦识别</RouterLink><span>｜</span>
      <RouterLink to="/practice/piano">钢琴练习</RouterLink><span>｜</span>
      <RouterLink to="/practice/guitar">吉他练习</RouterLink>
    </nav>
    <h1>实时和弦识别</h1>
    <p>当前基线支持十二个根音的大小三和弦，共 24 类。</p>
    <p class="mode-boundary" role="note">
      请同时、持续弹响和弦组成音；单音、七和弦及转位可能被判为“不确定”，不会强行更新主显示。
    </p>

    <p class="connection-state" aria-live="polite">连接状态：{{ connectionText }}</p>
    <el-button v-if="!connected" type="primary" :loading="connecting" @click="startRecognition">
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
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useLocalGuitar } from '@/composables/useLocalGuitar'
import { useChordStore } from '@/stores/chord'
import type { ChordQuality } from '@/types/chord'

const store = useChordStore()
const { connected, connecting, error, start, stop } = useLocalGuitar('chord', result => store.apply(result), () => store.reset())
const connectionText = computed(() => connected.value ? '浏览器本地识别中' : connecting.value ? '启动中' : '未启动')
const stableChordText = computed(() => store.isReady ? chordText(store.root, store.quality) : '未形成稳定和弦')
const signalStateText = computed(() => ({ stable: '稳定', unstable: '不稳定', silence: '静音' }[store.signalState]))
const rejectionText = computed(() => ({
  ambiguous: '候选过于接近', low_confidence: '置信度不足',
  low_chord_tone_ratio: '和弦组成音不足', low_spectral_energy: '有效频谱能量不足',
  low_similarity: '与模板相似度不足',
}[store.rejectionReason] ?? ''))

function qualityText(quality: ChordQuality | undefined): string {
  return quality === 'major' ? '大三和弦' : quality === 'minor' ? '小三和弦' : ''
}
function chordText(root: string, quality: ChordQuality | undefined): string {
  return root && quality ? root + ' ' + qualityText(quality) : '未形成稳定和弦'
}
function startRecognition(): void { void start() }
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
